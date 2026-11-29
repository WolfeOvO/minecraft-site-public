from pathlib import PurePosixPath
from urllib.parse import urlsplit,urlunsplit,unquote,quote
import posixpath
from .scope import canonical_url

def rewrite_url(value,page,manifest):
 if not value or value.startswith(('#','mailto:','tel:','data:')):return value
 u=urlsplit(value)
 if u.scheme or u.netloc:return value
 if u.path.startswith('/'):
  return value
 raw=unquote(u.path);rel=posixpath.normpath(posixpath.join(posixpath.dirname(page.source_rel),raw))
 if rel=='..' or rel.startswith('../'):raise ValueError('Link escapes docs: '+value+' in '+page.source_rel)
 known=manifest.known_docs
 if rel in known:target=canonical_url(rel,manifest.base)
 elif rel.rstrip('/')+'/index.md' in known:target=canonical_url(rel.rstrip('/')+'/index.md',manifest.base)
 elif rel+'.md' in known:target=canonical_url(rel+'.md',manifest.base)
 elif rel in manifest.static_files:target=manifest.base+'/'+quote(rel,safe="/:%@!$&'()*+,;=-._~")
 elif any((manifest.base+'/'+rel).startswith(x) for x in manifest.reserved_prefixes):target=manifest.base+'/'+rel
 else:raise ValueError('Unknown local link: '+value+' => '+rel+' in '+page.source_rel)
 return urlunsplit(('','',target,u.query,u.fragment))
