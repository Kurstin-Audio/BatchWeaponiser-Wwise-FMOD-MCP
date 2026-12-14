"""Existing byte preservation across recorded creations, not SDK ownership.

Pure byte maps only. Unknown/new object contents are reported, not authorized
by this comparison. Native original receipts and all creation properties/links
must still be authenticated by the owning pipeline.
"""
from copy import deepcopy
from xml.parsers import expat
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps, _compared_inventory
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span


class CreationMetadataPreservationError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


def _object_spans(raw):
    """Actual parsed top-level elements; comments/escaped IDs cannot substitute."""
    parser=expat.ParserCreate();depth=0;rows=[];current=None
    def start(name,attributes):
        nonlocal depth,current
        depth+=1
        if depth==2 and name=='object':
            begin=parser.CurrentByteIndex;end=begin;quote=None
            while end<len(raw):
                byte=raw[end]
                if quote is not None:
                    if byte==quote:quote=None
                elif byte in (34,39):quote=byte
                elif byte==62:break
                end+=1
            if end==len(raw):raise ValueError('Object header has no complete byte boundary')
            current=dict(id=_guid(attributes['id']),start=begin,header_end=end+1,
                self_closing=raw[begin:end].rstrip().endswith(b'/'))
    def end(name):
        nonlocal depth,current
        if depth==2 and name=='object':
            finish=current['header_end'] if current['self_closing'] else parser.CurrentByteIndex
            if not current['self_closing']:
                if raw[finish:finish+9]!=b'</object>':raise ValueError('Unsupported object closing byte spelling')
                finish+=9
            rows.append(dict(id=current['id'],start=current['start'],end=finish));current=None
        depth-=1
    def dtd(*args):raise ValueError('Metadata DTD is forbidden')
    parser.StartElementHandler=start;parser.EndElementHandler=end;parser.StartDoctypeDeclHandler=dtd
    parser.Parse(raw,True)
    return rows


def _shared_file(before,after,old_ids):
    left=_object_spans(before);right=_object_spans(after)
    retained=[row for row in right if row['id'] in old_ids]
    if [row['id'] for row in left]!=[row['id'] for row in retained]:
        raise ValueError('Existing Metadata object ordering changed')
    a=b=0
    for old,new in zip(left+[None],retained+[None]):
        old_start=len(before) if old is None else old['start']
        new_start=len(after) if new is None else new['start']
        old_gap=before[a:old_start];new_gap=after[b:new_start]
        added=[row for row in right if b<=row['start']<new_start and row['id'] not in old_ids]
        if not added:
            if old_gap!=new_gap:raise ValueError('Existing Metadata annotations/formatting changed')
        else:
            # Each gap permits only recorded object blocks plus indentation.
            # Existing annotations stay outside the one contiguous insertion.
            for previous,next_row in zip(added,added[1:]):
                if after[previous['end']:next_row['start']].strip():
                    raise ValueError('Unrecorded annotation/content inserted between created objects')
            _inserted_span(old_gap,new_gap,added[0]['start']-b,added[-1]['end']-b)
        if old is not None:
            if before[old['start']:old['end']]!=after[new['start']:new['end']]:
                raise ValueError('Existing Metadata object raw bytes changed')
            a=old['end'];b=new['end']


def verify_creation_metadata_preservation(before,after,created_records):
    """All original bytes, plus exactly the explicitly recorded new objects.

    This does not exempt an existing inverse link just because a child was
    created. A later independently authorized typed delta must prove that edit.
    """
    difference,inventories=_compare_byte_maps(before,after)
    report=dict(schema=1,existing_metadata_preserved=False,new_objects_accounted=False,
        metadata_diff=difference,raw_file_changes=[],
        causal_ownership_verified=False,creation_properties_qualified=False,
        authorization_verified=False,native_qualified=False,public_execution_qualified=False)
    try:
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):
                report['raw_file_changes'].append(dict(path=path,before_hex=before[path].hex() if path in before else None,
                    after_hex=after[path].hex() if path in after else None))
        left = _compared_inventory(inventories, 'before', before)
        right = _compared_inventory(inventories, 'after', after)
        if not difference['complete'] or not left['objects']:
            raise ValueError('Complete original and created Metadata inventories required')
        if type(created_records) is not list:raise ValueError('Exact original created object records required')
        wanted={}
        for record in created_records:
            if (type(record) is not dict or type(record.get('id')) is not str or _guid(record['id'])!=record['id']
                    or type(record.get('entity')) is not str or not record['entity']
                    or record['id'] in wanted or record['id'] in left['objects']):
                raise ValueError('Created record identity is duplicate, noncanonical or pre-existing')
            wanted[record['id']]=record['entity']
        if set(right['objects'])-set(left['objects'])!=set(wanted) or set(left['objects'])-set(right['objects']):
            raise ValueError('Added/removed Metadata identities differ from original creation records')
        for identifier,entity in wanted.items():
            if right['objects'][identifier]['class']!=entity:raise ValueError('Created Metadata class differs from original record')
        for identifier,row in left['objects'].items():
            if right['objects'][identifier]!=row:raise ValueError('Existing Metadata object changed during creation prefix')
        if set(before)-set(after):raise ValueError('Original Metadata file removed during creation')
        models={row['attributes']['serializationModel'] for row in left['documents'].values()}
        for path,raw in after.items():
            if path in before:
                if raw!=before[path]:
                    if not path.lower().endswith('.xml'):raise ValueError('Opaque Metadata changed during creation')
                    if left['documents'][path]['attributes']!=right['documents'][path]['attributes']:
                        raise ValueError('Existing Metadata document attributes changed')
                    _shared_file(before[path],raw,set(left['objects']))
            else:
                document=right['documents'].get(path)
                if (document is None or not document['order']
                        or any(set(row)!={'object'} or row['object'] not in wanted for row in document['order'])
                        or document['attributes']['serializationModel'] not in models):
                    raise ValueError('New Metadata file contains unrecorded objects/annotations or unknown serializer')
        report.update(existing_metadata_preserved=True,new_objects_accounted=True)
        return report
    except Exception as exc:
        report['error']=dict(type=type(exc).__name__,message=str(exc))
        raise CreationMetadataPreservationError(str(exc),deepcopy(report)) from exc
