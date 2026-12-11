from rest_framework import serializers


class PlanTripRequestSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=255, trim_whitespace=True)
    destination = serializers.CharField(max_length=255, trim_whitespace=True)
    departure_time = serializers.DateTimeField()
    load_weight_lb = serializers.FloatField(min_value=1000.0, max_value=160000.0)
    checkpoint_interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)
