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
    def test_older_than_400(self):
        self.say("我最喜欢的水果是蓝莓")
        for i in range(405):self.say("窗外的树"+str(i))
        self.assertIn("蓝莓",self.a.context(DESKTOP,"水果"))
        with self.a.db() as d:self.assertEqual(d.execute("SELECT count(*) FROM memories WHERE topic='偏好'").fetchone()[0],1)
        self.a.clear_own(self.phone)
        self.assertNotIn("蓝莓",self.a.context(DESKTOP,"水果"))
    def test_change(self):
        self.say("我喜欢吃辣")
        self.say("我喜欢吃辣",DESKTOP)
        self.say("我现在不喜欢吃辣了")
        self.say("她喜欢辣")
        self.say("我们明天去公园")
        with self.a.db() as d:
            rows=d.execute("select status,subject,event_day from memories order by src").fetchall()
        self.assertEqual([r[0] for r in rows],["superseded","active","active","active","active"])
        self.assertEqual(rows[3][1],"转述")
        self.assertEqual(rows[4][1],"共同")
        self.assertTrue(rows[4][2])
        self.say("昨天去看月亮")
        self.assertNotIn("月亮",self.a.context(DESKTOP,"月亮"))
        self.say("我喜欢吃辣吗？")
        with self.a.db() as d:self.assertEqual(d.execute("select count(*) from memories where status='active' and topic='偏好'").fetchone()[0],2)
    def test_edits(self):
        from v14_memory import manage
        self.say("我喜欢奶茶")
        item=manage(self.a,self.phone,{})["items"][0]
        with self.assertRaises(ValueError):manage(self.a,DESKTOP,dict(item,op="hide"))
        row=manage(self.a,self.phone,dict(item,op="edit",text="我喜欢热巧克力"))["items"][0]
        self.assertIn("奶茶",row["body"])
        self.assertNotIn("奶茶",self.a.context(DESKTOP,"奶茶"))
        row=manage(self.a,self.phone,dict(row,op="hide"))["items"][0]
        self.assertNotIn("巧克力",self.a.context(DESKTOP,"巧克力"))
        manage(self.a,self.phone,dict(row,op="restore"))
        self.assertIn("巧克力",self.a.context(DESKTOP,"巧克力"))
    def test_routes_and_backup(self):
        from shared_desktop import route_for
        from v14_memory import backup
        import ipaddress,sqlite3
        routes={s:ipaddress.ip_network(s+"/24",strict=False) for s in ["192.168.137.1","192.168.22.4"]}
        self.assertEqual(route_for(routes,"192.168.137.8"),"192.168.137.1")
        self.assertEqual(route_for(routes,"192.168.22.80"),"192.168.22.4")
        self.assertIsNone(route_for(routes,"10.0.1.4"))
        self.say("备份内容")
        saved=backup(self.a.path)
        self.a.clear_own(self.phone)
        c=sqlite3.connect(saved)
        self.assertEqual(c.execute("select count(*) from messages").fetchone()[0],2)
        c.close()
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
