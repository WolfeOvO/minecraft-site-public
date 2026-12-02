"""Layout-aware immutable payload views; no whole-payload reconstruction.

A small document is detached under its declared index budget. Larger layouts
return exact-key mappings or ordinal sequences backed by bounded reader queries.
"""
from collections.abc import ItemsView, Mapping, Sequence
from typing import Any


class RecordMapping(Mapping):
    def __init__(self, store, namespace):
        self.store, self.namespace = store, namespace

    def __getitem__(self, key):
        return self.store.payload_item(self.namespace, key)

    def __iter__(self):
        for key, _ in self.store.iter_payload(self.namespace):
            yield key

    def __len__(self):
        return self.store._v2()._payload_index(self.namespace)['record_count']

    def items(self) -> ItemsView:
        return _RecordItems(self)


class _RecordItems(ItemsView):
    def __init__(self, mapping: RecordMapping):
        super().__init__(mapping)
        self.records = mapping

    def __iter__(self):
        yield from self.records.store.iter_payload(self.records.namespace)


class RecordSequence(Sequence):
    def __init__(self, store, namespace):
        self.store, self.namespace = store, namespace

    def __len__(self):
        return self.store._v2()._payload_index(self.namespace)['record_count']

    def __getitem__(self, index):
        if isinstance(index, slice):
            raise ValueError('Iterate bounded payload elements instead of slicing')
        if not isinstance(index, int):
            raise TypeError('Payload array ordinal must be an integer')
        if index < 0:index += len(self)
        if not 0 <= index < len(self):raise IndexError(index)
        return self.store.payload_item(self.namespace, str(index))

    def __iter__(self):
        for ordinal, (key, value) in enumerate(self.store.iter_payload(self.namespace)):
            if key != str(ordinal):raise ValueError('Payload array ordinal mismatch')
            yield value


def document(store, name) -> Any:
    index = store._v2()._payload_index(name)
    if index['kind'] == 'small-payload-index':
        return store.small_payload(name)
    metadata = store.payload_metadata(name)
    if metadata.get('layout') == 'literal-tree-v1':
        return store.payload_view(name)
    collection = (RecordMapping(store, name) if index['collection_type'] == 'object'
                  else RecordSequence(store, name))
    root_key = index.get('root_key')
    if root_key is None:
        if metadata:raise ValueError('Record-only payload has no metadata envelope')
        return collection
    if root_key in metadata:raise ValueError('Payload root key conflicts with metadata')
    return {**metadata, root_key: collection}


def concrete(store, name):
    """Detached document for pure renderers that still serialize whole values.

    Every top-level record is detached under its own byte budget; callers must
    not treat this as a bounded-read path for a whole large payload.
    """
    from .tree_payload import TreeMapping, TreeSequence, materialize

    def freeze(item):
        if isinstance(item, (TreeMapping, TreeSequence)):
            return materialize(item, max_bytes=32*1024**2)
        if isinstance(item, Mapping):
            return {key: freeze(item[key]) for key in item}
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
            return [freeze(child) for child in item]
        return item

    value = document(store, name)
    if isinstance(value, (TreeMapping, TreeSequence)):
        if isinstance(value, TreeMapping):
            return {key: materialize(value[key], max_bytes=32*1024**2) for key in value}
        return [materialize(child, max_bytes=32*1024**2) for child in value]
    if isinstance(value, Mapping):
        return {key: freeze(child) for key, child in value.items()}
    return freeze(value)
