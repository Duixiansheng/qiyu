import os, tempfile, uuid, unittest
from pathlib import Path
from unittest.mock import patch
from shared_desktop import SharedOffice
from shared_memory import Archive, DESKTOP

class TestSpace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        (self.root/"test-space.flag").touch()
        self.a=SharedOffice(self.root).archive
        self.phone=self.a.identify(self.a.issue("实验平板"))
        self.a.set_profile(self.phone,{"nickname":"样机"})
    def say(self,text,actor=None):
        self.a.finish(actor or self.phone,uuid.uuid4().hex,text,"测试回答")
    def test_separate(self):
        self.say("测试专属内容")
        self.assertIn("测试平板",self.a.recall("我是谁",self.phone))
        self.assertIn("测试平板",self.a.recall("样机是我对象吗",DESKTOP))
        with patch.dict(os.environ,QIYU_FORMAL="1"):
            formal=SharedOffice(self.root).archive
            self.assertFalse(formal.testing)
            self.assertEqual(formal.devices(),[])
            self.assertNotIn("测试专属",formal.context(DESKTOP,"测试"))

if __name__=="__main__":unittest.main()
