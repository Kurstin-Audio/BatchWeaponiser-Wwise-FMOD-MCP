"""Compare container observations with their original bound project identity.

This is a spelling guard, not filesystem equivalence or authoring permission.
Never infer Windows semantics from the observing client OS or a later path.
"""
import re

from batchweaponiser.fmod.fmod_path_preservation import GUID


def same_bound_project(observed_path, observed_workspace, bound_identity):
    if type(bound_identity) is not dict:
        raise ValueError('Original container project identity is unreadable')
    original_path = bound_identity.get('project_file')
    original_workspace = bound_identity.get('workspace_id')
    if (type(original_path) is not str or not original_path
            or type(observed_path) is not str or not observed_path
            or type(original_workspace) is not str or not GUID.fullmatch(original_workspace)
            or type(observed_workspace) is not str or not GUID.fullmatch(observed_workspace)):
        raise ValueError('Container project path/workspace is unreadable')
    windows_path = bool(re.match(r'^[A-Za-z]:[\\/]|^\\\\[^\\]', original_path))
    def path_key(path):
        # Unicode casefold also merges distinct spellings such as straße/strasse.
        # Keep the existing explicit Windows lower/slash contract, not a claim
        # about OS case-sensitive directories, short names, links or junctions.
        return path.replace('\\', '/').lower() if windows_path else path
    return (path_key(observed_path) == path_key(original_path)
            and observed_workspace.lower() == original_workspace.lower())
