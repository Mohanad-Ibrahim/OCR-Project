from __future__ import annotations

from fastapi import APIRouter

from api.response_profiles import get_profile, list_profile_metadata


router = APIRouter(prefix="/api/v1/response-profiles", tags=["Service"])


@router.get("", summary="List available response profiles")
def list_response_profiles():
    return {"profiles": list_profile_metadata()}


@router.get("/{profile_name}", summary="Get response profile summary")
def get_response_profile(profile_name: str):
    return get_profile(profile_name).public_summary()
