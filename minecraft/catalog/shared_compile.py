"""Compile download-owning shared nodes without joining entire namespaces."""
from .ancillary import compile_payloads
from .json_spool import JsonSpool


def compile_shared_nodes(spool, *, registry, policy, names):
    """Run existing pure business compilers at their smallest ownership seam.

    Source subtrees and newly attached controls have the same explicit record
    limit as platform records. Global controls remain in the disk spool, never
    a Python list spanning all namespaces.
    """
    tree = JsonSpool(spool)
    count = 0

    def compile_one(payload):
        nonlocal count
        result = compile_payloads(payload, registry, policy, in_place=True)
        for row in result['ancillary-catalog.json']['controls']:
            key = row['presentation_id']
            if spool.contains('ancillary-controls', key):
                if spool.get('ancillary-controls', key) != row:
                    raise ValueError('Conflicting ancillary control identity')
                # Duplicate controls require an explicit disposition, rather
                # than an implicit loss of an observation in a UNIQUE index.
                raise ValueError('Duplicate ancillary control identity')
            spool.put('ancillary-controls', key, row)
            count += 1
        return result

    for name in names:
        namespace = 'source:'+name
        root = tree.at(namespace)
        if name in ('launchers.json','launchers_extra.json','launchers_policy.json'):
            continue
        if name == 'server.json':
            cores = tree.child(root, 'cores')
            for core, node in tree.children(cores):
                versions = tree.child(node, 'versions')
                for _, current in tree.children(versions):
                    value = tree.value(current)
                    result = compile_one({name: {'cores': {core: {'versions': [value]}}}})
                    tree.replace(current, result[name]['cores'][core]['versions'][0])
        elif name == 'resources.json':
            for loader, node in tree.children(root):
                if loader in ('forge','neoforge','optifine','liteloader','iris'):
                    for _, current in tree.children(node):
                        value = tree.value(current)
                        result = compile_one({name: {loader: [value]}})
                        tree.replace(current, result[name][loader][0])
                elif loader in ('fabric','quilt'):
                    for kind in ('loader','installer'):
                        try: versions = tree.child(node, kind)
                        except KeyError: continue
                        for _, current in tree.children(versions):
                            value = tree.value(current)
                            result = compile_one({name: {loader: {kind: [value]}}})
                            tree.replace(current, result[name][loader][kind][0])
        elif name == 'atomlib.json':
            # This is an explicitly bounded small namespace, not a fallback.
            value = tree.value(root, max_bytes=2*1024**2)
            result = compile_one({name: value})
            tree.replace(root, result[name])
        elif name == 'mcdwei.json':
            for pointer,field in ((('fcl','versions'),'release'),(('static','tools'),'tool')):
                try: collection=tree.at(namespace,pointer)
                except KeyError: continue
                for _,current in tree.children(collection):
                    value=tree.value(current)
                    payload=({'fcl':{'versions':[value]}} if field=='release'
                             else {'static':{'tools':[value]}})
                    result=compile_one({name:payload})
                    replacement=(result[name]['fcl']['versions'][0] if field=='release'
                                 else result[name]['static']['tools'][0])
                    tree.replace(current,replacement)
        else:
            raise ValueError('Shared control compiler not registered: '+name)
    launcher_names=tuple(name for name in names if name in
                         ('launchers.json','launchers_extra.json','launchers_policy.json'))
    if launcher_names:
        total=sum(tree.byte_size(tree.at('source:'+name)) for name in launcher_names)
        if total>2*1024**2:
            raise ValueError('Combined launcher configuration exceeds byte budget')
        payload={name:tree.value(tree.at('source:'+name),max_bytes=2*1024**2) for name in launcher_names}
        result=compile_one(payload)
        for name in launcher_names:tree.replace(tree.at('source:'+name),result[name])
        spool.put('shared-effective','launchers-effective.json',result['launchers-effective.json'])
    return {'success': True, 'scope': 'declared shared control compilers',
            'namespaces': list(names), 'controls': count}
