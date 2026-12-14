"""Known full Metadata stage costs, not SDK/failure/disk admission or authority."""
from batchweaponiser.fmod.fmod_instance_limit_capacity import _measure,_values
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES
from batchweaponiser.fmod.fmod_json_report import MAX_VALUES
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory,MAX_CONTENT_BYTES
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_saved_metadata_evidence import expand_saved_evidence


def planned_joint_prefix_evidence_capacity(before,sample,policy):
    """Known existing evidence only; future birth growth stays unqualified."""
    if (type(before) is not dict or type(sample) is not dict or type(policy) is not dict
            or policy.get('max_samples')!=31 or type(policy.get('max_samples')) is not int):
        raise ValueError('Original bounded preparation observations required')
    old=before.get('evidence',{});proof=sample.get('evidence',{})
    if (type(old) is not dict or old.get('complete') is not True
            or before.get('evidence_sha256')!=_hash(old)
            or type(proof) is not dict or proof.get('complete') is not True
            or proof.get('schema')!='private_settlement_joint_capture_v1'
            or proof.get('independent_observations')!=1
            or sample.get('evidence_sha256')!=_hash(proof)):
        raise ValueError('Complete original and joint preparation evidence required')
    for key in ('saved','pending','merged','saved_directories','pending_directories',
                'project_file_observation','project_identity'):
        if key not in before or key not in sample or sample[key]!=before[key]:
            raise ValueError('Original joint preparation prefix changed')
    saved_hex={path:value.hex() for path,value in before['saved'].items()}
    rows=expand_saved_evidence(old,saved_hex).get('observations')
    joint=expand_saved_evidence(proof,saved_hex).get('observations')
    if (old.get('saved_metadata_bundle') or {}).get('receipt')!=(proof.get('saved_metadata_bundle') or {}).get('receipt'):
        raise ValueError('Original joint preparation bundle differs')
    if (type(rows) is not list or len(rows)!=2 or rows[0]!=rows[1]
            or type(joint) is not list or len(joint)!=1 or type(joint[0]) is not dict
            or set(joint[0])!={'saved_hex','pending_hex','saved_tree','pending_tree',
                              'saved_directories','pending_directories'}):
        raise ValueError('Original double and joint single observation shapes required')
    for layer in ('saved','pending'):
        raw={path:value.hex() for path,value in before[layer].items()}
        if rows[0].get(layer+'_hex')!=raw or joint[0][layer+'_hex']!=raw:
            raise ValueError('Complete preparation bytes differ from resource evidence')
    byte_bound=33*(_measure(old)+_measure(proof))
    value_bound=33*(_values(old)+_values(proof))
    return dict(existing_prefix_ascii_bound=byte_bound,existing_prefix_value_bound=value_bound,
        known_existing_prefix_fits=byte_bound<=TOTAL_BYTES and value_bound<=MAX_VALUES,
        sample_count_bound=31,unknown_growth_capacity_qualified=False,
        whole_owner_capacity_qualified=False,native_qualified=False,authoring_admitted=False)


def planned_new_mode_metadata_capacity(observation,template,policy,*,joint_observation=None):
    """Conservative complete success costs; never allocate replicated samples."""
    if (type(observation) is not dict or observation.get('evidence',{}).get('complete') is not True
            or observation.get('evidence_sha256')!=_hash(observation['evidence'])
            or type(template) is not dict or template.get('contract_sha256')!=_hash({k:v for k,v in template.items() if k!='contract_sha256'})
            or type(policy) is not dict or type(policy.get('max_samples')) is not int or policy['max_samples']!=31):
        raise ValueError('Original complete observation/template/fixed sample policy required')
    before=observation['merged'];inventory=_inventory(before)
    if inventory['problems']:raise ValueError('Capacity cannot admit unreadable Metadata')
    input_evidence=observation['evidence']
    rows=input_evidence.get('observations')
    if 'saved_metadata_bundle' in input_evidence:
        saved_hex={path:raw.hex() for path,raw in observation['saved'].items()}
        rows=expand_saved_evidence(input_evidence,saved_hex).get('observations')
    if type(rows) is not list or len(rows)!=2 or rows[0]!=rows[1]:
        raise ValueError('Original repeated complete Metadata layers required')
    encoded={path:raw.hex() for path,raw in before.items()}
    row=rows[0]
    if (type(row) is not dict or type(row.get('saved_hex')) is not dict
            or type(row.get('pending_hex')) is not dict
            or {**row['saved_hex'],**row['pending_hex']}!=encoded
            or template.get('before_files')!=inventory['files']):
        raise ValueError('Original byte layers/template inventory do not match capacity input')
    saved_hex=row['saved_hex']
    from batchweaponiser.fmod.fmod_new_playlist_mode_metadata import _value_span
    lengths=[]
    for field in ('playlistMode','playbackMode'):
        source=before[template['source_file']]
        span=_value_span(source,template['source_id'],field)
        lengths.append(span[3]-span[2])
    # A field insertion adds literal bytes and fixed tags/indentation. Reserve
    # both fields at this same observed maximum for later retained copies.
    growth=2*(max(lengths)+512)
    evidence=_measure(observation['evidence'])+16*growth+4096
    joint_values=0
    if joint_observation is not None:
        proof=joint_observation.get('evidence',{}) if type(joint_observation) is dict else {}
        required=('saved','pending','merged','saved_directories','pending_directories',
                  'project_file_observation','project_identity')
        if (type(proof) is not dict or proof.get('schema')!='private_settlement_joint_capture_v1'
                or proof.get('complete') is not True or proof.get('independent_observations')!=1
                or joint_observation.get('evidence_sha256')!=_hash(proof)
                or any(key not in observation or key not in joint_observation
                       or joint_observation[key]!=observation[key] for key in required)
                or type(proof.get('observations')) is not list or len(proof['observations'])!=1
                or type(proof['observations'][0]) is not dict
                or (proof.get('saved_metadata_bundle') or {}).get('receipt')!=
                    (observation['evidence'].get('saved_metadata_bundle') or {}).get('receipt')
                or expand_saved_evidence(proof,saved_hex)['observations'][0].get('pending_hex')!=row['pending_hex']):
            raise ValueError('Fresh matching complete joint observation required for admission')
        entries=len(inventory['files'])+len(observation['saved_directories'])+len(observation['pending_directories'])+1
        # Do NOT subtract legacy evidence. Paths/membership stay exact in the
        # mode stage; reserve 4 KiB/entry beyond the complete measured new tree
        # for bounded native identity/time/size growth and fixed proof fields.
        evidence+=_measure(proof)+16*growth+4096*entries
        joint_values=_values(proof)+128*entries
    # Semantic report may retain before/after objects/fields and full raw hex.
    # Complete before inventory is included, not only the target object.
    difference=8*_measure(inventory)+8*sum(map(len,before.values()))+16*growth+65536
    diff_values=8*_values(inventory)+4096
    single_sample=evidence+difference+4096
    # Success stage includes samples + last evidence/comparison/template and
    # original journal wrappers. Conservative framing never subtracts copies.
    stage=31*single_sample+evidence+difference+_measure(template)+65536
    owner=4*stage+16*evidence+4*difference+1024*1024
    values=31*(diff_values+_values(observation['evidence'])+joint_values+128)+diff_values+_values(template)+4096
    return dict(schema=1,metadata_growth_bound=growth,full_layer_evidence_ascii_bound=evidence,
        complete_difference_ascii_bound=difference,sample_count_bound=31,
        single_stage_ascii_bound=stage,known_owner_components_ascii_bound=owner,
        stage_value_count_bound=values,state_record_limit=TOTAL_BYTES,report_value_limit=MAX_VALUES,
        known_components_fit=stage<=TOTAL_BYTES and owner<=TOTAL_BYTES and values<=MAX_VALUES
            and sum(map(len,before.values()))+growth<=MAX_CONTENT_BYTES,
        sdk_report_capacity_qualified=False,unknown_failure_capacity_qualified=False,
        disk_space_reserved=False,whole_owner_capacity_qualified=False,
        native_qualified=False,public_execution_qualified=False)
