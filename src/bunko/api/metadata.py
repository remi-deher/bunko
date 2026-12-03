from fastapi import APIRouter

from bunko.contracts import (
    BookMetadataIn,
    MetadataApplyIn,
    MetadataApplyOut,
    MetadataOut,
    MetadataPreviewIn,
    MetadataPreviewOut,
    SeriesMetadataIn,
)
from bunko.services import metadata as service

router = APIRouter(prefix='/api/metadata', tags=['metadata'])


@router.get('', response_model=MetadataOut)
def read(url: str):
    return service.read(url)


@router.put('/series', response_model=MetadataOut)
def save_series(body: SeriesMetadataIn):
    return service.save_series(body.url, body.fields.model_dump())


@router.put('/book', response_model=MetadataOut)
def save_book(body: BookMetadataIn):
    return service.save_book(body.url, body.name, body.fields.model_dump())


@router.post('/preview', response_model=MetadataPreviewOut)
def preview(body: MetadataPreviewIn):
    return service.preview(body.url, body.name, body.series.model_dump(), body.book.model_dump())


@router.post('/apply', response_model=MetadataApplyOut)
def apply(body: MetadataApplyIn):
    return service.apply(body.url)
