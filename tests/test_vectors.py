"""Run against local embedding service, with no real chat data."""
import tempfile,uuid,time
from pathlib import Path
from shared_memory import Archive,DESKTOP
from v14_memory import enable,grams
with tempfile.TemporaryDirectory() as td:
    a=Archive(Path(td)/"test.sqlite3")
    phone=a.identify(a.issue("模拟平板"))
    first="我最爱吃草莓和芒果"
    question="给对方买哪种水果比较合适"
    assert not grams(first)&grams(question)
    for q in [first,"台灯坏了","周末去图书馆","刚修好电脑","窗外在下雨"]:
        a.finish(phone,uuid.uuid4().hex,q,"模拟回复")
    assert "草莓" not in a.context(DESKTOP,question)
    a.index.start()
    try:
        for _ in range(100):
            with a.db() as d:
                if d.execute("SELECT count(vector) FROM memories").fetchone()[0]==5:break
            time.sleep(.4)
        with a.db() as d:
            assert enable(d)
            print("vectors",d.execute("select count(vector) from memories").fetchone()[0],a.index.error)
        reply=a.context(DESKTOP,question)
        print(reply)
        assert "草莓" in reply
    finally:a.index.close()
