"""Compile evidence-backed visitor targets; never request or guess a source URL."""
from copy import deepcopy

from ..mcappx_entry import is_node,valid_page,canonical_page
from .compile import url_status


def _landing_rank(offer):
    """Prefer the record published by the site that owns the destination."""
    host=str(offer.get('catalog_target') or '').lower()
    source=str(offer.get('source') or '').lower()
    return (0 if source and source in host else 1,
            0 if offer.get('kind')=='page' else 1,
            0 if offer.get('scope')=='source_entry' else 1,
            str(offer.get('provider') or ''),str(offer.get('artifact') or ''))


def _collapse_source_landings(offers):
    """One landing page is one control, however many packages pointed at it.

    MCAPPX publishes a version page per build; every package record of that
    build resolves to the same page. Rewriting each of them leaves the visitor
    with identical buttons (and duplicate counters) for one destination, so the
    source keeps a single visible control and the rest stay as excluded records.

    The same landing page also arrives through another source record: MCDownload
    lists the MCAPPX version page as a mirror, so one destination carried two
    records under two roots. Keying on the destination and its counter instead
    of on the source keeps one control per download, wherever it was recorded;
    the losing record is excluded with its URL, counter and file facts intact.
    """
    landings=[(index,offer) for index,offer in enumerate(offers)
              if offer.get('catalog_scope')=='source_entry' and offer.get('catalog_target')]
    # One control per source first: the packages of one build share the page.
    groups={}
    for index,offer in landings:
        groups.setdefault((offer.get('source'),offer['catalog_target']),[]).append((index,offer))
    for group in groups.values():
        if len(group)<2:
            continue
        keeper=min(group,key=lambda item:(_landing_rank(item[1]),item[0]))[1]
        for _,offer in group:
            if offer is keeper:
                continue
            offer.update(catalog_visible=False,catalog_status='duplicate_source_landing',
                         catalog_policy='duplicate_of_source_landing',
                         catalog_merged_into=offer['catalog_target'])
    # Then one control per download across sources: a mirror record that points
    # at another source's page with the same counter is that same button.
    def destination(offer):
        return offer.get('catalog_target') or offer.get('url')
    shared={}
    for index,offer in enumerate(offers):
        if offer.get('catalog_visible') is False or not destination(offer):
            continue
        shared.setdefault((destination(offer),offer.get('count_key')),[]).append((index,offer))
    for group in shared.values():
        if len(group)<2:
            continue
        keeper=min(group,key=lambda item:(_landing_rank(item[1]),item[0]))[1]
        for _,offer in group:
            if offer is keeper:
                continue
            offer.update(catalog_visible=False,catalog_status='duplicate_source_landing',
                         catalog_policy='duplicate_of_same_destination',
                         catalog_merged_into=destination(offer))


def resolve_targets(version,landing,*,in_place=False):
    """Preserve raw source URLs while making restricted nodes non-clickable."""
    result=version if in_place else deepcopy(version)
    for offer in result.get('offers',[]):
        url=offer.get('url') or ''
        source=offer.get('source')
        item_type=((offer.get('upstream') or {}).get('item') or {}).get('type') or ''
        if source=='mcdwei' and (is_node(url) or item_type in ('mcappx-jp','mcappx-us')):
            offer.update(catalog_visible=False,catalog_status='unresolved',
                         catalog_policy='exclude_regional_mcappx_node')
            continue
        related=(source in ('mcappx','mcappx_edu') or is_node(url) or
                 source=='mcdwei' and (valid_page(url) or item_type.startswith('mcappx-') or
                                      'MCAPPX' in (offer.get('provider') or '').upper()))
        if not related:
            continue
        candidates=[]
        own=(offer.get('source_ref') or {}).get('page')
        raw=((offer.get('source_ref') or {}).get('raw_version') or
             (offer.get('upstream') or {}).get('raw_version') or version.get('v'))
        for candidate in (own,url,landing.get(url)):
            if valid_page(candidate):
                candidates.append(canonical_page(candidate))
        if not candidates:
            # A sibling offer is evidence only within this source and raw owner.
            for other in version.get('offers',[]):
                other_raw=((other.get('source_ref') or {}).get('raw_version') or
                           (other.get('upstream') or {}).get('raw_version') or version.get('v'))
                if other.get('source')!=source or other_raw!=raw:
                    continue
                for candidate in ((other.get('source_ref') or {}).get('page'),other.get('url')):
                    if valid_page(candidate):candidates.append(canonical_page(candidate))
        if not candidates and raw==version.get('v'):
            meta=version.get('meta') or {}
            for candidate in ((meta.get(source) or {}).get('page'),meta.get('page')):
                if valid_page(candidate):candidates.append(canonical_page(candidate))
        unique=set(candidates)
        if len(unique)!=1:
            offer.update(catalog_visible=False,catalog_status='unresolved',
                         catalog_policy='exact_mcappx_landing_unresolved')
            continue
        target=unique.pop()
        offer.update(catalog_target=target,catalog_policy='mcappx_exact_source_landing',
                     catalog_provider='MCAPPX 下载页',catalog_arch='',catalog_variant='',
                     catalog_kind='site',catalog_scope='source_entry',catalog_label='MCAPPX 下载页')
    _collapse_source_landings(result.get('offers') or [])
    return result
