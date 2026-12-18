import re

from moderation.domain.errors import DomainError
from moderation.domain.events import PostSubmitted
from moderation.domain.model import Caption, ModerationCase, Post
from moderation.domain.ports import CaseRepository, EventPublisher

from .commands import SubmitPostCommand


def submit_post(
    command: SubmitPostCommand, cases: CaseRepository, bus: EventPublisher
) -> ModerationCase:
    if not command.caption.strip():
        raise DomainError("Caption must not be blank")
    image = command.image_ref
    if not image.storage_key.strip() or not re.fullmatch(
        r"[0-9a-fA-F]{64}", image.sha256
    ):
        raise DomainError("A storage key and a hexadecimal SHA-256 digest are required")
    case = ModerationCase.submit(Post(image, Caption(command.caption)))
    cases.save(case)
    bus.publish(PostSubmitted(case.id))
    return case
