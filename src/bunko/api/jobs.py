from fastapi import APIRouter

from bunko.contracts import GroupJobsCreatedOut, GroupPlanIn, GroupPlanOut, JobCreatedOut, JobIn, JobOut, JobStatusOut
from bunko.services import jobs as service

router = APIRouter(prefix='/api/jobs', tags=['jobs'])


@router.post('', response_model=GroupJobsCreatedOut | JobCreatedOut)
def add_job(b: JobIn):
    return service.create_job(b)


@router.post('/plan', response_model=GroupPlanOut)
def plan(b: GroupPlanIn):
    """Répartition qu'aurait un téléchargement de groupe, sans rien créer (l'interface l'affiche avant de lancer)."""
    return service.preview_group_plan(b)


@router.get('', response_model=list[JobOut])
def jobs():
    return service.list_jobs()


@router.post('/{job}/cancel', response_model=JobStatusOut)
def cancel(job: int):
    return service.cancel_job(job)


@router.post('/{job}/retry', response_model=JobCreatedOut)
def retry(job: int):
    return service.retry_job(job)
