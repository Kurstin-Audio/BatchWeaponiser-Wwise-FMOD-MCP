"""Known successful Metadata footprint; no XML writer or live-state substitute."""
from copy import deepcopy
from pathlib import PurePosixPath

from batchweaponiser.fmod.fmod_instance_limit_metadata import _prepare
from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content,_changes,MAX_CONTENT_BYTES
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits
from batchweaponiser.fmod.fmod_instance_limit_capacity import _measure
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES

SPACE='{http://www.w3.org/XML/1998/namespace}space'


def _preserve(attributes,inherited=False):
    mode=attributes.get(SPACE)
    return inherited if mode is None else mode=='preserve'


def planned_metadata_capacity(contract,state,content,binding,saved_directories):
    """Exact known inventories, conservative pending-file size/hash/field cases.

    Projection is solely for byte cost. Unknown failure diffs/SDK side effects
    must still be retained and are NOT qualified by this successful-case model.
    """
    rebuilt,inventory=_prepare(contract,state,content)
    if rebuilt!=binding or type(saved_directories) is not list or any(type(p) is not str for p in saved_directories):
        raise ValueError('Metadata footprint requires the original complete binding and directory list')
    filename=binding['source_file'];master=inventory['objects'][binding['master_id']]
    subset={filename:content[filename]}
    saved=compare_metadata_content(content,content)
    pending=compare_metadata_content(subset,subset)
    empty=compare_metadata_content({}, {})
    after=deepcopy(master);key='property:maxInstances'
    if binding['serialized_field_present']:
        after['fields'][key]['children'][0]['text']=str(binding['new_raw_value'])
    else:
        after['fields'][key]=dict(tag='property',attributes={'name':'maxInstances'},text=None,tail=None,
            children=[dict(tag='value',attributes={},text=str(binding['new_raw_value']),tail=None,children=[])])
        after['order'].append(key)
    # No XML bytes are generated. Unknown after hash/size are cost placeholders;
    # never returned as a usable comparison/contract or passed to validation.
    pending=deepcopy(pending)
    before_file=inventory['files'][filename]
    after_file=dict(size=MAX_CONTENT_BYTES,sha256='0'*64)
    if after_file['sha256']==before_file['sha256']:after_file['sha256']='1'*64
    pending['file_changes']=[dict(key=filename,before=before_file,after=after_file,before_present=True,after_present=True)]
    pending['changed_objects']=[dict(id=binding['master_id'],before_file=filename,after_file=filename,
        before_class=master['class'],after_class=master['class'],field_changes=_changes(master['fields'],after['fields']),
        structure_changes=_changes({k:v for k,v in master.items() if k!='fields'},
            {k:v for k,v in after.items() if k!='fields'}))]
    pending['after_content_sha256']='0'*64;pending['comparison_sha256']='0'*64
    common=dict(phase='verify_physical_metadata',metadata_delta_verified=False,executable=False,
        rollback_confirmed=False,saved_diff=saved,restoring=False,restored_pending_metadata=False,
        metadata_contract_sha256=binding['metadata_contract_sha256'],serialized_field_present=False,
        serialized_delta_span=dict(start=MAX_CONTENT_BYTES,end=MAX_CONTENT_BYTES,
            before=str(binding['original_raw_value']),after=str(binding['new_raw_value']),inserted_sha256='0'*64))
    directories=sorted({p.as_posix() for p in PurePosixPath(filename).parents if p!=PurePosixPath('.')})
    cases=((empty,[]),) if binding['no_op'] else ((pending,directories),(compare_metadata_content(subset,subset),directories),(empty,[]))
    rows=[dict(metadata={**common,'pending_diff':value},pending_directories=dirs,saved_directories=saved_directories)
        for value,dirs in cases]
    row=max(_measure(value) for value in rows)
    preserve=_preserve(master['attributes'],_preserve(inventory['documents'][filename]['attributes']))
    # Omitted field under xml:space=preserve may add significant whitespace in
    # its value tail/field tail. Complete overlay byte limit bounds their sum;
    # six ASCII JSON bytes per source byte is conservative without allocation.
    whitespace=6*max(0,MAX_CONTENT_BYTES-sum(map(len,content.values()))) if preserve and not binding['serialized_field_present'] and not binding['no_op'] else 0
    row+=whitespace
    records=owner_trace_limits()['metadata_records']
    array=2+records*row+records-1
    final=max(_measure(dict(saved_diff=saved,pending_diff=value,pending_directories=dirs,saved_directories=saved_directories))
        for value,dirs in cases)+whitespace
    return dict(metadata_record_limit=records,known_metadata_record_ascii_bound=row,
        known_metadata_array_ascii_bound=array,known_final_metadata_ascii_bound=final,
        preserved_insertion_whitespace_ascii_bound=whitespace,complete_record_limit=TOTAL_BYTES,
        known_metadata_components_fit=array+final<=TOTAL_BYTES,projection_used_as_live_evidence=False,
        failed_metadata_and_sdk_bounded=False,complete_owner_trace_bounded=False,complete_storage_bounded=False,
        native_qualified=False,public_execution_qualified=False)
