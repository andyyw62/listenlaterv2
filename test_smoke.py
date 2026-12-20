"""Run with: python -m unittest test_smoke (requires httpx in test environment)."""
import os, tempfile, unittest
from pathlib import Path
os.environ["LISTEN_LATER_DB"]=str(Path(tempfile.mkdtemp())/"test.sqlite3")
from fastapi.testclient import TestClient
from app import APP
HEADER={"X-Listen-Later":"1"}
class AccountsTest(unittest.TestCase):
    def test_two_account_workflow(self):
        a,b=TestClient(APP),TestClient(APP)
        def post(c,path,data): return c.post("/api/"+path,json=data,headers=HEADER)
        x=post(a,"register",{"handle":"listener_one","password":"test-password-1"})
        y=post(b,"register",{"handle":"listener_two","password":"test-password-2"})
        self.assertEqual(x.status_code,200); self.assertEqual(y.status_code,200)
        data=[{"title":"Example Album","artist":"Example Artist","kind":"Album","status":"To Listen","notes":"Private review"}]
        self.assertEqual(post(a,"import",data).json(),{"added":1,"skipped":0})
        self.assertEqual(post(a,"import",data).json(),{"added":0,"skipped":1})
        self.assertEqual(b.get("/api/library").json(),[])
        entry=a.get("/api/library").json()[0]
        entry.update(status="Listened",rating=9)
        self.assertEqual(post(a,"library",entry).status_code,200)
        uid=x.json()["id"]
        self.assertEqual(b.get("/api/people/"+uid).status_code,404)
        self.assertEqual(a.patch("/api/me",json={"shared":True},headers=HEADER).status_code,200)
        self.assertEqual(b.get("/api/people/"+uid).json()["completed"],1)
        self.assertNotIn("Private review",str(b.get("/api/people/"+uid).json()))
        self.assertEqual(post(b,"people/"+uid+"/follow",{"follow":True}).status_code,200)
        self.assertEqual(b.get("/api/people").json()[0]["following"],1)
        self.assertEqual(post(a,"projects",{"title":"Example artist","target":"Example Artist","type":"Artist","goal":1}).status_code,200)
        self.assertEqual(b.get("/api/projects").json(),[])
        b.delete("/api/library/"+entry["id"],headers=HEADER)
        self.assertEqual(len(a.get("/api/library").json()),1)
        self.assertEqual(a.post("/api/logout",headers=HEADER).status_code,200)
        self.assertEqual(a.get("/api/me").status_code,401)
        self.assertEqual(post(a,"login",{"handle":"listener_one","password":"test-password-1"}).status_code,200)
        self.assertEqual(a.get("/").status_code,200)
if __name__=="__main__": unittest.main()
