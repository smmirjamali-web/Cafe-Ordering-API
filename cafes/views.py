from rest_framework import generics, serializers
from rest_framework.permissions import SAFE_METHODS, AllowAny

from .access import CafeContext, CanManageCafe
from .models import Cafe


class CafeBrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cafe
        fields = (
            "slug", "name", "logo", "primary_color", "accent_color", "background_color",
            "font", "contact_phone", "contact_email", "address",
        )
        read_only_fields = ("slug",)

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            instance.save(update_fields=validated_data.keys())
        return instance


class CafeBrandView(CafeContext, generics.RetrieveUpdateAPIView):
    queryset = Cafe.objects.all()
    serializer_class = CafeBrandSerializer
    http_method_names = ("get", "head", "options", "patch")

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [AllowAny()]
        return [CanManageCafe()]

    def get_object(self):
        cafe = self.cafe
        self.check_object_permissions(self.request, cafe)
        return cafe
