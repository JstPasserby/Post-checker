from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from moderation.domain.errors import AssessmentContractError
from moderation.domain.events import AssessmentCompleted
from moderation.domain.model import CaseStatus, ModerationCase
from moderation.domain.ports import AssessmentProvider, CaseRepository, EventPublisher

from .commands import AssessPostCommand
from .errors import MLServiceUnavailable, MLTimeout, require_case

ASSESSMENT_TIMEOUT = 10
_workers = ThreadPoolExecutor(thread_name_prefix="assess")


def assess_post(
    command: AssessPostCommand,
    cases: CaseRepository,
    provider: AssessmentProvider,
    bus: EventPublisher,
) -> ModerationCase:
    case = require_case(cases, command.case_id)
    if case.status != CaseStatus.PENDING:
        # The aggregate permits retries only from FAILED_ASSESSMENT.
        case.retry()
        cases.save(case)

    # Only the immutable post crosses threads. A late result cannot mutate the case.
    future = _workers.submit(provider.assess, case.post)
    try:
        assessment = future.result(timeout=ASSESSMENT_TIMEOUT)
        case.attach_assessment(assessment)
    except (FutureTimeout, TimeoutError) as exc:
        future.cancel()
        case.fail_assessment()
        cases.save(case)
        raise MLTimeout("Assessment deadline exceeded") from exc
    except (AssessmentContractError, MLServiceUnavailable):
        case.fail_assessment()
        cases.save(case)
        raise

    cases.save(case)
    bus.publish(AssessmentCompleted(case.id, assessment.model_bundle_version))
    return case
