from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import serializers
from drf_spectacular.utils import extend_schema

from .models import Transaction


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = ['id', 'type', 'amount', 'balance_after', 'reference', 'description', 'created_at']


class TransactionHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            {
                "name": "type",
                "required": False,
                "in": "query",
                "description": "Filter by transaction type (deposit, withdrawal, bet_placed, bet_won, bet_lost, bet_refund, adjustment)",
                "schema": {"type": "string"}
            }
        ],
        responses={200: TransactionSerializer(many=True)}
    )
    def get(self, request):
        type_filter = request.query_params.get('type', None)

        transactions = Transaction.objects.filter(user=request.user)

        if type_filter in ['deposit', 'withdrawal', 'bet_placed', 'bet_won', 'bet_lost', 'bet_refund', 'adjustment']:
            transactions = transactions.filter(type=type_filter)

        serializer = TransactionSerializer(transactions, many=True)
        return Response({
            'success': True,
            'transactions': serializer.data
        })