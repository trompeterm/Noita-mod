import pytest

from noita_rl import exe_patch


def test_patches_keep_the_size_and_refuse_another_version():
    originals = [bytes.fromhex(old) for pairs in exe_patch.PATCHES.values() for old, _ in pairs]
    exe = b"\0".join(originals)
    patched = exe_patch.patch_exe(exe, exe_patch.PATCHES)
    assert len(patched) == len(exe) and not any(old in patched for old in originals)
    assert exe_patch.patch_exe(exe, ()) == exe
    for wrong in (b"another build", exe + exe):  # missing, or ambiguous
        with pytest.raises(ValueError, match="different version"):
            exe_patch.patch_exe(wrong, ["nowait"])
