from rest_framework import serializers


class StrictIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            raise serializers.ValidationError(
                "Use a JSON integer, without quotes or fractional digits."
            )
        return super().to_internal_value(data)


class ApiErrorDetailDto(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.JSONField(required=False)


class ApiErrorResponseDto(serializers.Serializer):
    error = ApiErrorDetailDto()
