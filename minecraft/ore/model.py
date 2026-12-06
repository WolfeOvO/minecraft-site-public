from dataclasses import dataclass
from types import MappingProxyType
@dataclass(frozen=True)
class PageSpec:
 source_rel:str; output_rel:str; url:str; title:str; tags:tuple[str,...]; platform:str|None; kind:str
@dataclass(frozen=True)
class Heading:
 id:str; level:int; text:str; channel:str=''; version:str=''; badge:str=''; links:str=''
@dataclass(frozen=True)
class LegacyHeading:
 id:str; level:int; text:str; occurrence:int
@dataclass(frozen=True)
class Manifest:
 base:str; pages:tuple[PageSpec,...]; known_docs:frozenset[str]; static_files:frozenset[str]; reserved_prefixes:tuple[str,...]
 @property
 def by_source(self):return MappingProxyType({p.source_rel:p for p in self.pages})
@dataclass(frozen=True)
class RenderedBody:
 html:str; headings:tuple[Heading,...]; tags:tuple[str,...]
@dataclass(frozen=True)
class NavNode:
 label:str; url:str|None; children:tuple['NavNode',...]=(); section:bool=False
@dataclass(frozen=True)
class AssetManifest:
 urls:dict[str,str]; sha256:dict[str,str]
@dataclass(frozen=True)
class BuildReceipt:
 success:bool; pages:int; manifest_path:str; assets_path:str; errors:tuple[str,...]
