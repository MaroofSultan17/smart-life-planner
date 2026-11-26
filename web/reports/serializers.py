from config.serializers import StrictIntegerField
from rest_framework import serializers

from reports.models import Report


class ReportCreateRequestDto(serializers.Serializer):
    trip_id = StrictIntegerField(min_value=1, help_text="One of your saved trips.")


class ReportResponseDto(serializers.ModelSerializer):
    trip_id = serializers.IntegerField(read_only=True)
    download_url = serializers.CharField(source="get_download_url", read_only=True)

    class Meta:
        model = Report
        fields = (
            "id",
            "kind",
            "trip_id",
            "source_revision",
            "currency",
            "generated_at",
            "download_url",
        )
