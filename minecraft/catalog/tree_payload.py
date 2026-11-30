"""Lazy, immutable nested payloads; only budgeted leaves become Python values.

Literal tuple paths are encoded as JSON, so dots, slashes, URL query strings and
numeric object keys cannot collide. Expanded containers keep key-order blocks
separate from values. No compatibility method materializes an expanded root.
"""
from collections.abc import Mapping, Sequence
from typing import Any
import json


def node_key(pointer):
    return 'node:'+json.dumps(pointer, ensure_ascii=False, separators=(',', ':'))


def keys_key(pointer, number):
    return 'keys:'+json.dumps(pointer, ensure_ascii=False, separators=(',', ':'))+':'+str(number)


def write_tree(writer, namespace, tree, node, *, leaf_bytes):
    if not isinstance(leaf_bytes, int) or not 1 <= leaf_bytes <= 2*1024**2:
        raise ValueError('Positive bounded payload leaf byte budget required')
    block_size=128
    def rows(current, pointer):
        kind=tree.kind(current)
        if tree.byte_size(current)<=leaf_bytes or kind=='scalar':
            yield node_key(pointer), {'kind':'value','value':tree.value(current)}
            return
        count=tree.db.execute('SELECT COUNT(*) FROM json_nodes WHERE parent=?',(current,)).fetchone()[0]
        yield node_key(pointer), {'kind':kind,'count':count,'key_block_size':block_size}
        block=[];number=0;size=2
        for key,_ in tree.children(current):
            encoded=len(json.dumps(key,ensure_ascii=False).encode('utf-8'))+1
            if encoded>leaf_bytes:
                raise ValueError('Payload container key exceeds leaf byte budget')
            # A fixed number per block keeps ordinal lookup independent of key
            # lengths. Byte growth is rejected instead of changing block math.
            if size+encoded>2*1024**2:
                raise ValueError('Payload key block exceeds index byte budget')
            block.append(key);size+=encoded
            if len(block)==block_size:
                yield keys_key(pointer,number), {'keys':block}
                block=[];number+=1;size=2
        if block:yield keys_key(pointer,number), {'keys':block}
        for key,child in tree.children(current):
            yield from rows(child,pointer+(key,))
    return writer.write_payload_records(namespace,rows(node,()),
        metadata={'layout':'literal-tree-v1','leaf_bytes':leaf_bytes},root_key=None)


class TreeAccess:
    def __init__(self, reader, namespace):
        self.reader,self.namespace=reader,namespace

    def value(self,pointer) -> Any:
        row=self.reader.payload_item(self.namespace,node_key(pointer))
        kind=row.get('kind')
        if kind=='value':return row['value']
        if kind=='object':return TreeMapping(self,pointer,row)
        if kind=='array':return TreeSequence(self,pointer,row)
        raise ValueError('Invalid tree payload node')

    def keys(self,pointer,row):
        count=row['count'];block_size=row['key_block_size'];seen=0
        if not isinstance(count,int) or count<0 or block_size!=128:
            raise ValueError('Invalid tree payload container')
        for number in range((count+block_size-1)//block_size):
            keys=self.reader.payload_item(self.namespace,keys_key(pointer,number))['keys']
            expected=min(block_size,count-seen)
            if (not isinstance(keys,list) or len(keys)!=expected or not all(isinstance(k,str) for k in keys)):
                raise ValueError('Invalid tree payload key block')
            for key in keys:
                yield key
                seen+=1
        if seen!=count:raise ValueError('Incomplete tree container')


class TreeMapping(Mapping):
    def __init__(self,access,pointer,row):
        self.access,self.pointer,self.row=access,pointer,row

    def __getitem__(self,key):
        if not isinstance(key,str):raise KeyError(key)
        return self.access.value(self.pointer+(key,))

    def __iter__(self):
        yield from self.access.keys(self.pointer,self.row)

    def __len__(self):
        return self.row['count']


class TreeSequence(Sequence):
    def __init__(self,access,pointer,row):
        self.access,self.pointer,self.row=access,pointer,row

    def __len__(self):
        return self.row['count']

    def __getitem__(self,index):
        if isinstance(index,slice):
            raise ValueError('Use bounded element iteration, not collection slicing')
        if not isinstance(index,int):raise TypeError('Array ordinal must be an integer')
        if index<0:index+=len(self)
        if not 0<=index<len(self):raise IndexError(index)
        return self.access.value(self.pointer+(str(index),))

    def __iter__(self):
        for index,key in enumerate(self.access.keys(self.pointer,self.row)):
            if key!=str(index):raise ValueError('Payload array ordinal mismatch')
            yield self.access.value(self.pointer+(key,))


def materialize(value, *, max_bytes):
    """Detach a single record for existing pure renderers under an explicit cap.

    Expanded namespace roots remain forbidden, even if a caller supplies a
    larger budget. Mapping/array traversal stops before retaining excess data.
    """
    if type(max_bytes) is not int or not 0 < max_bytes <= 32*1024**2:
        raise ValueError('A bounded record byte budget is required')
    if isinstance(value, (TreeMapping, TreeSequence)) and not value.pointer:
        raise ValueError('Whole payload materialization is forbidden by the record budget')
    used = 0
    def charge(size):
        nonlocal used
        used += size
        if used > max_bytes:
            raise ValueError('JSON record exceeds materialization byte budget')
    def visit(item):
        if isinstance(item, Mapping):
            charge(2);result = {}
            for key in item:
                charge(len(json.dumps(key, ensure_ascii=False).encode('utf-8')) + 1 + bool(result))
                result[key] = visit(item[key])
            return result
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
            charge(2);result = []
            for child in item:
                charge(bool(result));result.append(visit(child))
            return result
        charge(len(json.dumps(item, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')))
        return item
    return visit(value)
