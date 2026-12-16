from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Sum, Q, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from .models import User
from matches.permissions import IsAdminUser
from matches.models import Match, Bet
from payments.models import DepositRequest, WithdrawalRequest
from wallet.models import Transaction


def get_date_range(period, start_date_str=None, end_date_str=None):
    """
    Returns (start_dt, end_dt, start_label, end_label).
    The start datetime is inclusive and the end datetime is exclusive.
    """
    now = timezone.now()
    today = now.date()

    # Custom range requires both dates
    if start_date_str or end_date_str:
        if not (start_date_str and end_date_str):
            raise ValidationError({
                "detail": ["Both start_date and end_date are required for a custom range."]
            })
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            raise ValidationError({"detail": ["Invalid date format. Use YYYY-MM-DD."]})

        if start_date > end_date:
            raise ValidationError({"detail": ["start_date cannot be later than end_date."]})

        start_dt = timezone.make_aware(datetime.combine(start_date, time.min))
        end_dt = timezone.make_aware(
            datetime.combine(end_date + timedelta(days=1), time.min)
        )
        return start_dt, end_dt, start_date_str, end_date_str

    if period == "today":
        start_dt = timezone.make_aware(datetime.combine(today, time.min))
        return start_dt, now, str(today), str(today)

    if period == "7days":
        start_date = today - timedelta(days=6)
        start_dt = timezone.make_aware(datetime.combine(start_date, time.min))
        return start_dt, now, str(start_date), str(today)

    if period == "30days":
        start_date = today - timedelta(days=29)
        start_dt = timezone.make_aware(datetime.combine(start_date, time.min))
        return start_dt, now, str(start_date), str(today)

    if period == "last_year":
        start_date = today - timedelta(days=364)
        start_dt = timezone.make_aware(datetime.combine(start_date, time.min))
        return start_dt, now, str(start_date), str(today)

    if period == "all":
        return None, None, None, None

    raise ValidationError({
        "period": ["Invalid period. Use today, 7days, 30days, last_year, or all."]
    })


def zero():
    return Decimal("0.00")


class AdminDashboardView(APIView):
    """
    GET /api/auth/admin/dashboard/
    """
    permission_classes = [IsAdminUser]

    @extend_schema(
        parameters=[
            OpenApiParameter(name="period", type=OpenApiTypes.STR, location=OpenApiParameter.QUERY,
                             description="today | 7days | 30days | last_year | all", required=False),
            OpenApiParameter(name="start_date", type=OpenApiTypes.DATE, location=OpenApiParameter.QUERY, required=False),
            OpenApiParameter(name="end_date", type=OpenApiTypes.DATE, location=OpenApiParameter.QUERY, required=False),
        ]
    )
    def get(self, request):
        period = request.query_params.get("period", "last_year")
        start_date_str = request.query_params.get("start_date")
        end_date_str = request.query_params.get("end_date")

        start_dt, end_dt, start_label, end_label = get_date_range(
            period, start_date_str, end_date_str
        )

        def in_range(qs, field):
            if start_dt and end_dt:
                return qs.filter(
                    **{
                        f"{field}__gte": start_dt,
                        f"{field}__lt": end_dt,
                    }
                )
            return qs

        # ===================== USERS =====================
        users_qs = User.objects.filter(role="user")
        admins_qs = User.objects.filter(role="admin")

        users_lifetime = {
            "total_users": users_qs.count(),
            "active_users": users_qs.filter(is_active=True).count(),
            "inactive_users": users_qs.filter(is_active=False).count(),
            "total_admins": admins_qs.count(),
            "regular_admins": admins_qs.filter(is_superuser=False).count(),
            "super_admins": admins_qs.filter(is_superuser=True).count(),
        }
        users_period = {
            "new_registrations": in_range(users_qs, "date_joined").count(),
        }
        users_current = {
            "active_users": users_qs.filter(is_active=True).count(),
            "inactive_users": users_qs.filter(is_active=False).count(),
        }

        # ===================== MATCHES =====================
        matches_qs = Match.objects.all()

        matches_lifetime = {
            "total_matches": matches_qs.count(),
            "upcoming": matches_qs.filter(status="UPCOMING").count(),
            "live": matches_qs.filter(status="LIVE").count(),
            "bet_closed": matches_qs.filter(status="BET_CLOSED").count(),
            "completed": matches_qs.filter(status="COMPLETED").count(),
            "cancelled": matches_qs.filter(status="CANCELLED").count(),
        }
        matches_period = {
            "matches_created": in_range(matches_qs, "created_at").count(),
        }
        matches_current = {
            "upcoming": matches_qs.filter(status="UPCOMING").count(),
            "live": matches_qs.filter(status="LIVE").count(),
            "bet_closed": matches_qs.filter(status="BET_CLOSED").count(),
        }

        # ===================== BETS =====================
        bets_qs = Bet.objects.all()

        def bet_stats(qs):
            agg = qs.aggregate(
                total_bets=Count("id"),
                pending=Count("id", filter=Q(status="pending")),
                won=Count("id", filter=Q(status="won")),
                lost=Count("id", filter=Q(status="lost")),
                refunded=Count("id", filter=Q(status="refunded")),
                cancelled=Count("id", filter=Q(status="cancelled")),
                total_stake=Coalesce(Sum("stake"), Value(zero())),
            )
            return {
                "total_bets": agg["total_bets"],
                "pending": agg["pending"],
                "won": agg["won"],
                "lost": agg["lost"],
                "refunded": agg["refunded"],
                "cancelled": agg["cancelled"],
                "total_stake": str(agg["total_stake"]),
            }

        bets_lifetime = bet_stats(bets_qs)
        bets_period = bet_stats(in_range(bets_qs, "created_at"))

        # Winning payouts from actual transactions
        won_txns = Transaction.objects.filter(type="bet_won")
        bets_lifetime["total_winning_payout"] = str(
            won_txns.aggregate(total=Coalesce(Sum("amount"), Value(zero())))["total"]
        )
        bets_period["total_winning_payout"] = str(
            in_range(won_txns, "created_at").aggregate(
                total=Coalesce(Sum("amount"), Value(zero()))
            )["total"]
        )

        # ===================== DEPOSITS =====================
        deposits_qs = DepositRequest.objects.all()

        def deposit_request_stats(qs):
            agg = qs.aggregate(
                total=Count("id"),
                pending=Count("id", filter=Q(status="pending")),
                approved=Count("id", filter=Q(status="approved")),
                rejected=Count("id", filter=Q(status="rejected")),
            )
            return {
                "total_requests": agg["total"],
                "pending": agg["pending"],
                "approved": agg["approved"],
                "rejected": agg["rejected"],
            }

        deposits_lifetime = deposit_request_stats(deposits_qs)
        deposits_period = deposit_request_stats(in_range(deposits_qs, "created_at"))

        # Approved amount uses processed_at
        approved_deposits = DepositRequest.objects.filter(status="approved")
        deposits_lifetime["total_approved_amount"] = str(
            approved_deposits.aggregate(total=Coalesce(Sum("amount"), Value(zero())))["total"]
        )
        deposits_period["total_approved_amount"] = str(
            in_range(approved_deposits, "processed_at").aggregate(
                total=Coalesce(Sum("amount"), Value(zero()))
            )["total"]
        )

        # ===================== WITHDRAWALS =====================
        withdrawals_qs = WithdrawalRequest.objects.all()

        def withdrawal_request_stats(qs):
            agg = qs.aggregate(
                total=Count("id"),
                pending=Count("id", filter=Q(status="pending")),
                paid=Count("id", filter=Q(status="paid")),
                rejected=Count("id", filter=Q(status="rejected")),
            )
            return {
                "total_requests": agg["total"],
                "pending": agg["pending"],
                "paid": agg["paid"],
                "rejected": agg["rejected"],
            }

        withdrawals_lifetime = withdrawal_request_stats(withdrawals_qs)
        withdrawals_period = withdrawal_request_stats(in_range(withdrawals_qs, "created_at"))

        # Paid amount uses processed_at
        paid_withdrawals = WithdrawalRequest.objects.filter(status="paid")
        withdrawals_lifetime["total_paid_amount"] = str(
            paid_withdrawals.aggregate(total=Coalesce(Sum("amount"), Value(zero())))["total"]
        )
        withdrawals_period["total_paid_amount"] = str(
            in_range(paid_withdrawals, "processed_at").aggregate(
                total=Coalesce(Sum("amount"), Value(zero()))
            )["total"]
        )

        # ===================== WALLET =====================
        total_wallet_balance = User.objects.filter(role="user").aggregate(
            total=Coalesce(Sum("wallet_balance"), Value(zero()))
        )["total"]

        def wallet_stats(qs):
            agg = qs.aggregate(
                # Credits
                deposit_credits=Coalesce(Sum("amount", filter=Q(type="deposit")), Value(zero())),
                winnings_credits=Coalesce(Sum("amount", filter=Q(type="bet_won")), Value(zero())),
                bet_refund_credits=Coalesce(Sum("amount", filter=Q(type="bet_refund")), Value(zero())),
                withdrawal_refund_credits=Coalesce(Sum("amount", filter=Q(type="withdrawal_refund")), Value(zero())),
                adjustment_credits=Coalesce(
                    Sum("amount", filter=Q(type="adjustment", direction="credit")), Value(zero())
                ),
                # Debits (do NOT include bet_lost)
                bet_debits=Coalesce(Sum("amount", filter=Q(type="bet_placed")), Value(zero())),
                withdrawal_debits=Coalesce(Sum("amount", filter=Q(type="withdrawal")), Value(zero())),
                adjustment_debits=Coalesce(
                    Sum("amount", filter=Q(type="adjustment", direction="debit")), Value(zero())
                ),
            )
            total_credits = (
                agg["deposit_credits"] + agg["winnings_credits"] +
                agg["bet_refund_credits"] + agg["withdrawal_refund_credits"] +
                agg["adjustment_credits"]
            )
            total_debits = (
                agg["bet_debits"] + agg["withdrawal_debits"] + agg["adjustment_debits"]
            )
            return {
                "total_credits": str(total_credits),
                "total_debits": str(total_debits),
                "deposit_credits": str(agg["deposit_credits"]),
                "winnings_credits": str(agg["winnings_credits"]),
                "bet_refund_credits": str(agg["bet_refund_credits"]),
                "withdrawal_refund_credits": str(agg["withdrawal_refund_credits"]),
                "adjustment_credits": str(agg["adjustment_credits"]),
                "bet_debits": str(agg["bet_debits"]),
                "withdrawal_debits": str(agg["withdrawal_debits"]),
                "adjustment_debits": str(agg["adjustment_debits"]),
            }

        tx_qs = Transaction.objects.all()
        wallet_lifetime = wallet_stats(tx_qs)
        wallet_period = wallet_stats(in_range(tx_qs, "created_at"))
        wallet_current = {"total_wallet_balance": str(total_wallet_balance)}

        # ===================== CHARTS =====================
        def build_chart(qs, amount_field=None, date_field="created_at", group_by_month=False):
            if start_dt and end_dt:
                start = start_dt.date()
                end = (end_dt - timedelta(microseconds=1)).date()

                # Monthly charts for last year; daily charts for shorter periods.
                group_by_month = period in ["last_year", "all"]

                # Custom date ranges longer than 90 days use monthly grouping.
                if start_date_str and end_date_str:
                    group_by_month = (end - start).days > 90

            else:
                # All available history, grouped monthly.
                end = timezone.now().date()

                earliest = (
                    qs.exclude(**{f"{date_field}__isnull": True})
                    .order_by(date_field)
                    .values_list(date_field, flat=True)
                    .first()
                )

                if earliest:
                    earliest_date = earliest.date() if isinstance(earliest, datetime) else earliest
                    start = earliest_date.replace(day=1)
                else:
                    start = end.replace(day=1)

                group_by_month = True

            qs = qs.filter(**{
                f"{date_field}__date__gte": start,
                f"{date_field}__date__lte": end,
            })

            trunc = TruncMonth if group_by_month else TruncDate
            if amount_field:
                data = (
                    qs.annotate(period=trunc(date_field))
                    .values("period")
                    .annotate(value=Coalesce(Sum(amount_field), Value(zero())))
                    .order_by("period")
                )
            else:
                data = (
                    qs.annotate(period=trunc(date_field))
                    .values("period")
                    .annotate(value=Count("id"))
                    .order_by("period")
                )

            data_map = {
                item["period"].date() if isinstance(item["period"], datetime) else item["period"]: item["value"]
                for item in data
                if item["period"]
            }
            result = []
            current = start
            while current <= end:
                key = current.replace(day=1) if group_by_month else current
                val = data_map.get(key, zero() if amount_field else 0)
                result.append({
                    "date": str(key),
                    "amount" if amount_field else "count": str(val) if amount_field else val
                })
                if group_by_month:
                    # move to next month
                    if current.month == 12:
                        current = current.replace(year=current.year + 1, month=1, day=1)
                    else:
                        current = current.replace(month=current.month + 1, day=1)
                else:
                    current += timedelta(days=1)
            return result

        charts = {
            "deposits": build_chart(
                DepositRequest.objects.filter(status="approved"),
                amount_field="amount",
                date_field="processed_at"
            ),
            "withdrawals": build_chart(
                WithdrawalRequest.objects.filter(status="paid"),
                amount_field="amount",
                date_field="processed_at"
            ),
            "bets": build_chart(Bet.objects.all(), amount_field="stake"),
            "registrations": build_chart(
                User.objects.filter(role="user"),
                amount_field=None,
                date_field="date_joined"
            ),
        }

        # ===================== RECENT ACTIVITY =====================
        activities = []

        for u in in_range(User.objects.filter(role="user"), "date_joined").order_by("-date_joined")[:8]:
            activities.append({
                "type": "user_registration",
                "user_id": u.id,
                "user_name": u.name,
                "user_mobile": u.mobile,
                "amount": None,
                "status": "active" if u.is_active else "inactive",
                "timestamp": u.date_joined,
            })

        for d in in_range(DepositRequest.objects.select_related("user"), "created_at").order_by("-created_at")[:8]:
            activities.append({
                "type": "deposit",
                "user_id": d.user_id,
                "user_name": d.user.name,
                "user_mobile": d.user.mobile,
                "amount": str(d.amount),
                "status": d.status,
                "timestamp": d.created_at,
            })

        for w in in_range(WithdrawalRequest.objects.select_related("user"), "created_at").order_by("-created_at")[:8]:
            activities.append({
                "type": "withdrawal",
                "user_id": w.user_id,
                "user_name": w.user.name,
                "user_mobile": w.user.mobile,
                "amount": str(w.amount),
                "status": w.status,
                "timestamp": w.created_at,
            })

        for b in in_range(Bet.objects.select_related("user"), "created_at").order_by("-created_at")[:8]:
            activities.append({
                "type": "bet",
                "user_id": b.user_id,
                "user_name": b.user.name,
                "user_mobile": b.user.mobile,
                "amount": str(b.stake),
                "status": b.status,
                "timestamp": b.created_at,
            })

        activities = sorted(activities, key=lambda x: x["timestamp"], reverse=True)[:10]

        # ===================== OVERVIEW =====================
        overview = {
            "lifetime": {
                "total_users": users_lifetime["total_users"],
                "total_admins": users_lifetime["total_admins"],
                "total_matches": matches_lifetime["total_matches"],
                "total_bets": bets_lifetime["total_bets"],
                "total_wallet_balance": str(total_wallet_balance),
            },
            "selected_period": {
                "new_users": users_period["new_registrations"],
                "matches_created": matches_period["matches_created"],
                "bets_placed": bets_period["total_bets"],
                "deposits_approved_amount": deposits_period["total_approved_amount"],
                "withdrawals_paid_amount": withdrawals_period["total_paid_amount"],
            },
            "current": {
                "active_users": users_current["active_users"],
                "live_matches": matches_current["live"],
                "upcoming_matches": matches_current["upcoming"],
                "pending_deposits": deposits_lifetime["pending"],
                "pending_withdrawals": withdrawals_lifetime["pending"],
            },
        }

        return Response({
            "success": True,
            "message": "Dashboard retrieved successfully",
            "data": {
                "filters": {
                    "period": "custom" if (start_date_str and end_date_str) else period,
                    "start_date": start_label,
                    "end_date": end_label,
                },
                "overview": overview,
                "users": {
                    "lifetime": users_lifetime,
                    "selected_period": users_period,
                    "current": users_current,
                },
                "matches": {
                    "lifetime": matches_lifetime,
                    "selected_period": matches_period,
                    "current": matches_current,
                },
                "bets": {
                    "lifetime": bets_lifetime,
                    "selected_period": bets_period,
                },
                "deposits": {
                    "lifetime": deposits_lifetime,
                    "selected_period": deposits_period,
                },
                "withdrawals": {
                    "lifetime": withdrawals_lifetime,
                    "selected_period": withdrawals_period,
                },
                "wallet": {
                    "current": wallet_current,
                    "lifetime": wallet_lifetime,
                    "selected_period": wallet_period,
                },
                "charts": charts,
                "recent_activity": activities,
            }
        })

