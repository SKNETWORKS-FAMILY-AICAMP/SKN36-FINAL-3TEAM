"""요청 값 확인 (docs/policies/api.md 3장)"""

from rest_framework import serializers

from config.api import PageSerializer

from .consents import REQUIRED_KINDS
from .models import ConsentVersion, DeletionRequest, User

Kind = ConsentVersion.Kind


class PasswordSerializer(serializers.Serializer):
    # 비밀번호는 앞뒤 공백도 그대로 확인한다. 너무 긴 값은 확인하는 데 오래 걸려 받지 않는다.
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class LoginSerializer(PasswordSerializer):
    username = serializers.CharField(max_length=150)


class AdminLoginSerializer(PasswordSerializer):
    email = serializers.CharField(max_length=254)


class CodeSerializer(serializers.Serializer):
    """OTP와 이메일 코드"""

    code = serializers.RegexField(r"\A[0-9]{6}\Z", trim_whitespace=False)


class MemberSearchSerializer(PageSerializer):
    keyword = serializers.CharField(max_length=254, default="", allow_blank=True)
    memberType = serializers.ChoiceField(
        choices=User.MemberType.choices, default=None, allow_null=True
    )


class DeletionListSerializer(PageSerializer):
    status = serializers.ChoiceField(choices=DeletionRequest.Status.choices, default=None)


class SettingsSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=User.Language.choices)


class CurrentConsentSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=User.Language.choices)
    kind = serializers.ChoiceField(choices=Kind.choices, required=False)


class AgreedField(serializers.Field):
    """true만 받는다. "true"나 1은 동의로 보지 않는다."""

    default_error_messages = {"not_agreed": "Must be true."}

    def to_internal_value(self, data):
        if data is not True:
            self.fail("not_agreed")
        return data


class AgreementSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.choices)
    version = serializers.CharField(max_length=20, trim_whitespace=False)
    agreed = AgreedField()


class ConsentSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=User.Language.choices)
    consents = AgreementSerializer(many=True, allow_empty=False)

    def validate_consents(self, consents):
        """[{"kind": "terms", "version": "v1"}]를 {"terms": "v1"}로 바꾼다."""
        versions = {item["kind"]: item["version"] for item in consents}
        if len(versions) != len(consents):
            raise serializers.ValidationError("Same kind twice.", code="duplicate")
        return versions


class SignupSerializer(ConsentSerializer):
    """Google 가입. 약관과 개인정보에 모두 동의해야 한다. 녹음 동의는 여기서 받지 않는다."""

    def validate_consents(self, consents):
        versions = super().validate_consents(consents)
        if set(versions) - set(REQUIRED_KINDS):
            raise serializers.ValidationError("Not needed here.", code="invalid_choice")
        if set(versions) != set(REQUIRED_KINDS):
            raise serializers.ValidationError("Agree to both.", code="required")
        return versions
