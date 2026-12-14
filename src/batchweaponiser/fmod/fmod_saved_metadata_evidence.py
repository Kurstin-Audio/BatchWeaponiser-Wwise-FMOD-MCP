"""Lossless references to an already verified private saved Metadata bundle."""
from batchweaponiser.fmod.fmod_source_sync import _hash


def factor_saved_evidence(observation, snapshot):
    """Retain separate observations and their original byte proof by reference.

    This runs after a caller has independently captured and checked the saved
    layer against the original, disjoint journal bundle. Pending bytes, native
    inventories, and every observation's outer evidence remain independent.
    """
    evidence = observation['evidence']
    original_sha = observation['evidence_sha256']
    if (_hash(evidence) != original_sha or evidence.get('complete') is not True
            or 'saved_metadata_bundle' in evidence or snapshot.get('storage') != 'bundle_v1'):
        raise ValueError('Original complete Metadata evidence and bundle required')
    saved_hex = {name: raw.hex() for name, raw in observation['saved'].items()}
    saved_sha = _hash(saved_hex)
    if saved_sha != snapshot.get('files_sha256'):
        raise ValueError('Saved Metadata does not match the original verified bundle')
    rows = []
    for row in evidence['observations']:
        if row.get('saved_hex') != saved_hex:
            raise ValueError('Cannot factor a different saved Metadata observation')
        rows.append({key: value for key, value in row.items() if key != 'saved_hex'})
    factored = {**evidence, 'observations': rows, 'saved_metadata_bundle': {
        'receipt': dict(snapshot['bundle_receipt']), 'saved_hex_sha256': saved_sha,
        'original_evidence_sha256': original_sha,
    }}
    return {**observation, 'evidence': factored, 'evidence_sha256': _hash(factored)}


def expand_saved_evidence(proof, saved_hex):
    """Reconstruct and verify the original evidence using complete saved bytes."""
    reference = proof.get('saved_metadata_bundle')
    if reference is None:
        if any(row.get('saved_hex') != saved_hex for row in proof['observations']):
            raise ValueError('Complete saved Metadata observation differs')
        return proof
    if (type(reference) is not dict or set(reference) != {'receipt', 'saved_hex_sha256', 'original_evidence_sha256'}
            or _hash(saved_hex) != reference['saved_hex_sha256']
            or any('saved_hex' in row for row in proof['observations'])):
        raise ValueError('Saved Metadata bundle evidence changed')
    restored = {key: value for key, value in proof.items() if key != 'saved_metadata_bundle'}
    restored['observations'] = [{**row, 'saved_hex': dict(saved_hex)} for row in proof['observations']]
    if _hash(restored) != reference['original_evidence_sha256']:
        raise ValueError('Expanded Metadata evidence does not match the original capture')
    return restored


def read_saved_evidence(journal, proof):
    """Read the full original record through the guarded existing bundle reader."""
    from batchweaponiser.fmod.fmod_private_metadata_bundle import read_metadata_bundle

    reference = proof.get('saved_metadata_bundle')
    if reference is None:
        return proof
    content = read_metadata_bundle(journal, reference['receipt'])
    return expand_saved_evidence(proof, {name: raw.hex() for name, raw in content.items()})
