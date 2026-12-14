"""Pure exact placement byte proof; original SDK/journal/native authority separate."""
from copy import deepcopy
from xml.parsers import expat
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps
from batchweaponiser.fmod.fmod_creation_metadata_preservation import _object_spans
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span,_leaf
from batchweaponiser.fmod.fmod_audio_consumers import _guid


class EventPlacementMetadataError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def _fields(raw,identifier):
    parser=expat.ParserCreate();depth=0;owner=None;pending=None;leaf=None;rows=[]
    def opening(index):
        end=index;quote=None
        while end<len(raw):
            byte=raw[end]
            if quote is not None:
                if byte==quote:quote=None
            elif byte in (34,39):quote=byte
            elif byte==62:return end+1,raw[index:end].rstrip().endswith(b'/')
            end+=1
        raise ValueError('Incomplete Metadata field opening')
    def start(tag,attrs):
        nonlocal depth,owner,pending,leaf
        depth+=1
        if depth==2 and tag=='object':owner=_guid(attrs.get('id'))
        if depth==3 and owner==identifier:
            index=parser.CurrentByteIndex;finish,closed=opening(index)
            pending={'key':tag+':'+attrs.get('name',''),'start':index,'children':[],
                '_opening_end':finish,'_self_closing':closed}
        if depth==4 and owner==identifier:
            index=parser.CurrentByteIndex;opening_end,closed=opening(index)
            leaf={'start':index,'value_start':opening_end,'_self_closing':closed}
    def end(tag):
        nonlocal depth,owner,pending,leaf
        if depth==4 and owner==identifier:
            index=parser.CurrentByteIndex;closed=leaf.pop('_self_closing')
            leaf.update(value_end=leaf['value_start'] if closed else index,
                end=leaf['value_start'] if closed else raw.index(b'>',index)+1)
            pending['children'].append(leaf);leaf=None
        if depth==3 and owner==identifier:
            # For a self-closing field Expat may already point at a following
            # closing tag. Use its OWN recorded opening, never that neighbour.
            index=parser.CurrentByteIndex
            closed=pending.pop('_self_closing');opening_end=pending.pop('_opening_end')
            finish=opening_end if closed else raw.index(b'>',index)+1
            rows.append({**pending,'end':finish});pending=None
        if depth==2:owner=None
        depth-=1
    parser.StartElementHandler=start;parser.EndElementHandler=end
    parser.StartDoctypeDeclHandler=lambda *args:(_ for _ in ()).throw(ValueError('Metadata DTD forbidden'))
    parser.Parse(raw,True);return rows


def _conserve_object(before,after,identifier,allowed):
    old=[r for r in _object_spans(before) if r['id']==identifier][0]
    new=[r for r in _object_spans(after) if r['id']==identifier][0]
    left=_fields(before,identifier);right=_fields(after,identifier)
    oldkeys={r['key'] for r in left}
    retained=[r for r in right if r['key'] in oldkeys]
    if [r['key'] for r in left]!=[r['key'] for r in retained]:raise ValueError('Existing placement fields removed/reordered')
    a=old['start'];b=new['start']
    for oldfield,newfield in zip(left+[None],retained+[None]):
        x=old['end'] if oldfield is None else oldfield['start'];y=new['end'] if newfield is None else newfield['start']
        additions=[r for r in right if b<=r['start']<y and r['key'] not in oldkeys]
        if any(r['key'] not in allowed for r in additions):raise ValueError('Unreviewed placement field inserted')
        if additions:
            if any(after[u['end']:v['start']].strip() for u,v in zip(additions,additions[1:])):
                raise ValueError('Unreviewed annotation inserted between placement fields')
            _inserted_span(before[a:x],after[b:y],additions[0]['start']-b,additions[-1]['end']-b)
        elif before[a:x]!=after[b:y]:raise ValueError('Placement object headers/annotations/formatting changed')
        if oldfield is not None:
            if oldfield['key'] in allowed:
                if oldfield['key']=='relationship:items':
                    if len(newfield['children'])!=len(oldfield['children'])+1:raise ValueError('Expected one parent destination insertion')
                    child=newfield['children'][-1]
                    _inserted_span(before[oldfield['start']:oldfield['end']],after[newfield['start']:newfield['end']],
                                   child['start']-newfield['start'],child['end']-newfield['start'])
                else:
                    if len(oldfield['children'])!=1 or len(newfield['children'])!=1:raise ValueError('Expected exact placement leaf')
                    u=oldfield['children'][0];v=newfield['children'][0]
                    if (before[oldfield['start']:u['value_start']]!=after[newfield['start']:v['value_start']]
                            or before[u['value_end']:oldfield['end']]!=after[v['value_end']:newfield['end']]):
                        raise ValueError('Placement changed existing field markup')
            elif before[oldfield['start']:oldfield['end']]!=after[newfield['start']:newfield['end']]:
                raise ValueError('Unreviewed placement field bytes changed')
            a=oldfield['end'];b=newfield['end']


def verify_event_placement_metadata(before,after,entry):
    difference,inventories=_compare_byte_maps(before,after)
    report=dict(schema=1,placement_metadata_verified=False,metadata_diff=difference,
        raw_file_changes=[],native_qualified=False,authorization_verified=False,full_creation_qualified=False)
    try:
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):report['raw_file_changes'].append(dict(path=path,
                before_hex=before[path].hex() if path in before else None,after_hex=after[path].hex() if path in after else None))
        if set(before)!=set(after) or not report['metadata_diff']['complete']:raise ValueError('Complete same-file placement Metadata required')
        left,right=inventories['before'],inventories['after']
        if left['problems'] or right['problems'] or set(left['objects'])!=set(right['objects']):raise ValueError('Placement object inventory changed')
        if (type(entry) is not dict or entry.get('field') not in {'name','folder'}
                or _guid(entry.get('event_id'))!=entry.get('event_id') or _guid(entry.get('parent_id'))!=entry.get('parent_id')
                or entry['event_id']==entry['parent_id']):raise ValueError('Exact original Event/parent entry required')
        root=entry['event_id'];parent=entry['parent_id'];old=left['objects'].get(root);new=right['objects'].get(root)
        if not old or not new or old['class']!='Event' or new['class']!='Event' or old['file']!=new['file']:
            raise ValueError('Exact original Event Metadata required')
        field=entry['field'];tag='property' if field=='name' else 'relationship';allowed={root:{tag+':'+field}}
        expected=entry['after'];node,text=_leaf(new,field,tag)
        if node['children'][0]['tail'] is not None:raise ValueError('Unreviewed text inside placement field')
        if text!=expected:raise ValueError('Parsed placement field differs from original entry')
        if tag+':'+field in old['fields']:
            oldnode,original=_leaf(old,field,tag)
            if oldnode['children'][0]['tail'] is not None:raise ValueError('Unknown original placement field text')
            if original!=entry['before']:raise ValueError('Original placement field differs from before entry')
        elif entry['before'] not in (None,''):raise ValueError('Missing field cannot prove nonempty before value')
        if field=='folder':
            if entry['before'] is not None or expected!=parent:raise ValueError('Existing folder migration not authorized')
            p=left['objects'].get(parent);q=right['objects'].get(parent)
            if not p or not q or p['class'] not in {'EventFolder','MasterEventFolder'} or p['class']!=q['class'] or p['file']!=q['file']:
                raise ValueError('Original exact placement parent Metadata required')
            def members(row):
                relation=row['fields'].get('relationship:items')
                if relation is None:return []
                if relation['attributes']!={'name':'items'} or relation['text'] is not None:raise ValueError('Unknown serialized parent items')
                values=[]
                for child in relation['children']:
                    if child['tag']!='destination' or child['attributes'] or child['children'] or child['tail'] is not None:
                        raise ValueError('Unknown serialized parent destination')
                    values.append(child['text'])
                if any(_guid(v)!=v for v in values) or len(set(values))!=len(values):raise ValueError('Parent items noncanonical/duplicated')
                return values
            original=members(p)
            if root in original or members(q)!=original+[root]:raise ValueError('Parent items changed beyond exact root append')
            allowed[parent]={'relationship:items'}
        changed_files={left['objects'][id]['file'] for id in allowed}
        for path in before:
            if path not in changed_files:
                if before[path]!=after[path]:raise ValueError('Placement changed another Metadata file')
                continue
            if left['documents'][path]['attributes']!=right['documents'][path]['attributes']:raise ValueError('Placement serializer changed')
            oldspans=_object_spans(before[path]);newspans=_object_spans(after[path])
            if [r['id'] for r in oldspans]!=[r['id'] for r in newspans]:raise ValueError('Placement object order changed')
            a=b=0
            for oldspan,newspan in zip(oldspans,newspans):
                if before[path][a:oldspan['start']]!=after[path][b:newspan['start']]:raise ValueError('Placement document annotations changed')
                identifier=oldspan['id']
                if identifier in allowed:_conserve_object(before[path],after[path],identifier,allowed[identifier])
                elif before[path][oldspan['start']:oldspan['end']]!=after[path][newspan['start']:newspan['end']]:
                    raise ValueError('Placement changed unrelated object bytes')
                a=oldspan['end'];b=newspan['end']
            if before[path][a:]!=after[path][b:]:raise ValueError('Placement document footer changed')
        report['placement_metadata_verified']=True;return report
    except Exception as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        raise EventPlacementMetadataError(str(error),deepcopy(report)) from error
