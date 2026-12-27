from typing import Literal

from pydantic import BaseModel, computed_field

class VersionIndexManifest(BaseModel):

    class _Version(BaseModel):
        id: str
        type: Literal["release", "snapshot", "old_beta", "old_alpha"]
        url: str
        releaseTime: str
        sha1: str
        complianceLevel: Literal[1, 0]

    versions: list[_Version]

    @computed_field
    @property
    def versions_map(self) -> dict[str, _Version]:
        return {v.id: v for v in self.versions}

class AssetsObjects(BaseModel):
    class _Objects(BaseModel):
        hash: str
        size: int
    
    objects: dict[str, _Objects]

    virtual: bool = False
    map_to_resources: bool = False