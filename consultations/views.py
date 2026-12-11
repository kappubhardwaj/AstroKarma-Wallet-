from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsProviderRole, IsSessionParticipant, IsUserRole
from wallet.models import Wallet

from .models import ConsultationSession, InvalidStateTransition
from .serializers import (
    AssignSessionSerializer,
    ConsultationSessionSerializer,
    CreateSessionSerializer,
)
from .services import bill_active_session, end_session


class SessionListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role == User.Role.USER:
            sessions = ConsultationSession.objects.filter(user=request.user)
        else:
            sessions = ConsultationSession.objects.filter(provider=request.user)
        serializer = ConsultationSessionSerializer(sessions, many=True)
        return Response(serializer.data)

    def post(self, request):
        if request.user.role != User.Role.USER:
            return Response(
                {"error": "Only users can create sessions"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CreateSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        per_minute_cost = serializer.validated_data.get(
            "per_minute_cost", Decimal("50.00")
        )

        session = ConsultationSession.objects.create(
            user=request.user,
            per_minute_cost=per_minute_cost,
            status=ConsultationSession.Status.UNASSIGNED,
        )
        return Response(
            ConsultationSessionSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


class SessionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            session = ConsultationSession.objects.get(pk=pk)
        except ConsultationSession.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if request.user not in (session.user, session.provider):
            return Response(status=status.HTTP_403_FORBIDDEN)
        return Response(ConsultationSessionSerializer(session).data)


class SessionAssignView(APIView):
    permission_classes = [IsAuthenticated, IsUserRole]

    def post(self, request, pk):
        serializer = AssignSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            try:
                session = ConsultationSession.objects.select_for_update().get(
                    pk=pk, user=request.user
                )
            except ConsultationSession.DoesNotExist:
                return Response(status=status.HTTP_404_NOT_FOUND)

            try:
                provider = User.objects.get(
                    id=serializer.validated_data["provider_id"],
                    role=User.Role.PROVIDER,
                )
            except User.DoesNotExist:
                return Response(
                    {"error": "Provider not found"},
                    status=status.HTTP_404_NOT_FOUND,
                )

            try:
                session.transition_to(ConsultationSession.Status.ASSIGNED)
            except InvalidStateTransition as e:
                return Response(
                    {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
                )

            session.provider = provider
            session.save(update_fields=["status", "provider", "updated_at"])

        return Response(ConsultationSessionSerializer(session).data)


class SessionAcceptView(APIView):
    permission_classes = [IsAuthenticated, IsProviderRole]

    def post(self, request, pk):
        with transaction.atomic():
            try:
                session = ConsultationSession.objects.select_for_update().get(
                    pk=pk, provider=request.user
                )
            except ConsultationSession.DoesNotExist:
                return Response(status=status.HTTP_404_NOT_FOUND)

            try:
                session.transition_to(
                    ConsultationSession.Status.ACCEPTED_BY_PROVIDER
                )
            except InvalidStateTransition as e:
                return Response(
                    {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
                )

            session.save(update_fields=["status", "updated_at"])

        return Response(ConsultationSessionSerializer(session).data)


class SessionStartView(APIView):
    permission_classes = [IsAuthenticated, IsUserRole]

    def post(self, request, pk):
        with transaction.atomic():
            try:
                session = ConsultationSession.objects.select_for_update().get(
                    pk=pk, user=request.user
                )
            except ConsultationSession.DoesNotExist:
                return Response(status=status.HTTP_404_NOT_FOUND)

            try:
                session.transition_to(ConsultationSession.Status.IN_PROGRESS)
            except InvalidStateTransition as e:
                return Response(
                    {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
                )

            active_count = ConsultationSession.objects.filter(
                user=request.user,
                status=ConsultationSession.Status.IN_PROGRESS,
            ).exclude(pk=session.pk).count()
            if active_count > 0:
                return Response(
                    {"error": "You already have an active session"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            wallet = Wallet.objects.select_for_update().get(user=request.user)
            min_balance = session.per_minute_cost * 5
            if wallet.balance < min_balance:
                return Response(
                    {
                        "error": (
                            f"Insufficient balance. Minimum required: "
                            f"{min_balance} (5 x {session.per_minute_cost}/min). "
                            f"Current balance: {wallet.balance}"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            session.started_at = timezone.now()
            session.save(update_fields=["status", "started_at", "updated_at"])

        return Response(ConsultationSessionSerializer(session).data)


class SessionEndView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            session = ConsultationSession.objects.get(pk=pk)
        except ConsultationSession.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        if request.user not in (session.user, session.provider):
            return Response(status=status.HTTP_403_FORBIDDEN)

        if request.user.role == User.Role.USER:
            ended_by_role = ConsultationSession.EndedBy.USER
        else:
            ended_by_role = ConsultationSession.EndedBy.PROVIDER

        try:
            session = end_session(session.id, ended_by_role)
        except InvalidStateTransition as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
            )

        return Response(ConsultationSessionSerializer(session).data)


class SessionBillView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request, pk):
        try:
            session = ConsultationSession.objects.get(pk=pk)
        except ConsultationSession.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        if request.user not in (session.user, session.provider):
            return Response(status=status.HTTP_403_FORBIDDEN)

        try:
            result = bill_active_session(session.id)
        except InvalidStateTransition as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
            )

        session.refresh_from_db()
        return Response(
            {
                "billing": result,
                "session": ConsultationSessionSerializer(session).data,
            }
        )


class SessionSimulateView(APIView):
    """Debug: shift started_at backwards to simulate elapsed time for demos."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        minutes = int(request.data.get("minutes", 1))
        if minutes < 1 or minutes > 60:
            return Response(
                {"error": "minutes must be between 1 and 60"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            try:
                session = ConsultationSession.objects.select_for_update().get(
                    pk=pk
                )
            except ConsultationSession.DoesNotExist:
                return Response(status=status.HTTP_404_NOT_FOUND)

            if session.status != ConsultationSession.Status.IN_PROGRESS:
                return Response(
                    {"error": "Session must be in_progress"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            session.started_at -= timedelta(minutes=minutes)
            session.save(update_fields=["started_at", "updated_at"])

        return Response(
            {
                "message": f"Simulated {minutes} minute(s) elapsed",
                "started_at": session.started_at.isoformat(),
            }
        )


class SessionCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            try:
                session = ConsultationSession.objects.select_for_update().get(
                    pk=pk
                )
            except ConsultationSession.DoesNotExist:
                return Response(status=status.HTTP_404_NOT_FOUND)

            if request.user not in (session.user, session.provider):
                return Response(status=status.HTTP_403_FORBIDDEN)

            try:
                session.transition_to(ConsultationSession.Status.CANCELLED)
            except InvalidStateTransition as e:
                return Response(
                    {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
                )

            session.ended_at = timezone.now()
            if request.user.role == User.Role.USER:
                session.ended_by = ConsultationSession.EndedBy.USER
            else:
                session.ended_by = ConsultationSession.EndedBy.PROVIDER
            session.end_reason = "Cancelled"
            session.save()

        return Response(ConsultationSessionSerializer(session).data)
