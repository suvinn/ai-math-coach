from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import ApiUsage
from .usage import chats_today, cost, start_of_today


@admin.register(get_user_model())
class StudentAdmin(UserAdmin):
    """학생별 사용량을 보고 하루 질문 수를 바꾼다."""
    list_display = ('username', 'first_name', 'daily_chat_limit', 'today', 'month', 'is_active')
    list_editable = ('daily_chat_limit',)
    fieldsets = UserAdmin.fieldsets + (('챗봇', {'fields': ('daily_chat_limit',)}),)

    @admin.display(description='오늘 질문')
    def today(self, user):
        return chats_today(user)

    @admin.display(description='이번 달 예상 비용')
    def month(self, user):
        dollars = cost(user.api_usage.filter(created_at__gte=start_of_today().replace(day=1)))
        return '가격을 모르는 모델이 있음' if dollars is None else f'${dollars:.3f}'


@admin.register(ApiUsage)
class ApiUsageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'user', 'purpose', 'model', 'input_tokens', 'cached_tokens', 'output_tokens')
    list_filter = ('purpose', 'model', 'user')
    list_select_related = ('user',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
