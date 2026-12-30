from rest_framework import serializers

from .models import Notification, NotificationTemplate
from .services import render_sms_template


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'notification_type', 'channel', 'title', 'message',
                  'is_sent', 'sent_at', 'created_at']


class NotificationTemplateSerializer(serializers.ModelSerializer):
    notification_type = serializers.ChoiceField(choices=Notification.NOTIFICATION_TYPE)

    class Meta:
        model = NotificationTemplate
        fields = ['id', 'notification_type', 'sms_template', 'email_subject',
                  'email_template', 'description']

    def validate_sms_template(self, value):
        try:
            render_sms_template(value, {"order_id": "", "customer_name": "", "table_number": ""})
        except ValueError as exc:
            raise serializers.ValidationError("متغیر قالب پیامک معتبر نیست.") from exc
        return value
