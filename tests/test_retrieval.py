import importlib.util
import io
import pathlib
import tarfile
import tempfile
import unittest
import zipfile
spec=importlib.util.spec_from_file_location("ci",pathlib.Path(__file__).parents[1]/"scripts/ci.py")
ci=importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)
class RetrievalTests(unittest.TestCase):
    def test_valid_metadata_and_wrong_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"archive.tgz"
            with tarfile.open(path,"w:gz") as t:
                for name,data in {"source-commit.txt":b"a"*40,"source-revision.txt":b"a"*40,"build-ok.txt":b"true"}.items():
                    info=tarfile.TarInfo(name);info.size=len(data);t.addfile(info,io.BytesIO(data))
            self.assertEqual(("a"*40,True,3),ci.inspect_tar(path,"a"*40))
            with self.assertRaises(ValueError): ci.inspect_tar(path,"b"*40)
    def test_reject_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"archive.tgz"
            with tarfile.open(path,"w:gz") as t:
                info=tarfile.TarInfo("../outside");info.size=1;t.addfile(info,io.BytesIO(b"x"))
            with self.assertRaises(ValueError): ci.inspect_tar(path,None)
    def test_reject_plaintext_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            with zipfile.ZipFile(root/"test.zip","w") as z:
                z.writestr("build.log","private")
            with self.assertRaises(ValueError): ci.checked_zip(root/"test.zip",root/"output")
            self.assertFalse((root/"output").exists())
    def test_accept_single_ciphertext(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            with zipfile.ZipFile(root/"test.zip","w") as z: z.writestr("paired-ci-result.cms",b"ciphertext")
            ci.checked_zip(root/"test.zip",root/"output")
            self.assertEqual(b"ciphertext",(root/"output").read_bytes())
if __name__=="__main__": unittest.main()
