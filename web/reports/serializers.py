from config.serializers import StrictIntegerField
from rest_framework import serializers

from reports.models import Report


class ReportCreateRequestDto(serializers.Serializer):
    trip_id = StrictIntegerField(
        min_value=1, required=False, help_text="Exactly one owned source: trip_id or budget_id."
    )
    budget_id = StrictIntegerField(min_value=1, required=False)
    source_token = serializers.RegexField(
        regex=r"^[0-9a-f]{64}$",
        max_length=64,
        required=False,
        help_text=(
            "Required for money; from GET money report preview. Covers funds, carry and refund "
            "dependencies."
        ),
    )

    def validate(self, values):
        if ("trip_id" in values) == ("budget_id" in values):
            raise serializers.ValidationError("Supply exactly one trip_id or budget_id.")
        if "budget_id" in values and "source_token" not in values:
            raise serializers.ValidationError(
                {"source_token": "Open the money report preview first."}
            )
        return values


class ReportResponseDto(serializers.ModelSerializer):
    trip_id = serializers.IntegerField(read_only=True)
    budget_id = serializers.IntegerField(read_only=True, allow_null=True)
    download_url = serializers.CharField(source="get_download_url", read_only=True)

    class Meta:
        model = Report
        fields = (
            "id",
            "kind",
            "trip_id",
            "budget_id",
            "source_token",
            "source_revision",
            "currency",
            "generated_at",
            "download_url",
        )
