from rest_framework import serializers


class ApiErrorDetailDto(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.JSONField(required=False)


class ApiErrorResponseDto(serializers.Serializer):
    error = ApiErrorDetailDto()
