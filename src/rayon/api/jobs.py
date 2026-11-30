from fastapi import APIRouter

from rayon.models import Job
from rayon.services import jobs as service

router = APIRouter(prefix='/api/jobs')


@router.post('')
def add_job(b: Job):
    return service.create_job(b)


@router.get('')
def jobs():
    return service.list_jobs()


@router.post('/{job}/cancel')
def cancel(job: int):
    return service.cancel_job(job)


@router.post('/{job}/retry')
def retry(job: int):
    return service.retry_job(job)
