import concurrent.futures,subprocess,sys,time,json,hashlib,uuid,urllib.request as u
name="ph-recovery-"+uuid.uuid4().hex[:12]
def docker(*args):return subprocess.check_output(["docker",*args],text=True).strip()
boot="""import sys,time,pathlib,subprocess
subprocess.run([sys.executable,'-m','alembic','-c','backend/alembic.ini','upgrade','head'],check=True)
sys.path.insert(0,'backend')
import printhoarder.library as lib,uvicorn
sync=lib.fsync
def pause(fd):
 sync(fd)
 flag=pathlib.Path('/tmp/test-only-import-paused')
 if not flag.exists():
  flag.touch()
  time.sleep(180)
lib.fsync=pause
uvicorn.run('printhoarder.web:create_web_app',factory=True,host='0.0.0.0',port=8000,log_level='error')
"""
source=b"solid recovery\n facet normal 0 0 1\n outer loop\n vertex 0 0 0\n vertex 1 0 0\n vertex 0 1 0\n endloop\n endfacet\nendsolid recovery\n"
docker("run","-d","--name",name,"-p","127.0.0.1::8000","-v","/var/lib/printhoarder/catalog","-v","/var/lib/printhoarder/models",sys.argv[1],"python","-c",boot)
try:
 def ready():
  url="http://"+docker("port",name,"8000/tcp")
  for _ in range(150):
   try:u.urlopen(url+"/api/health",timeout=2).close();return url
   except OSError:time.sleep(.2)
  raise RuntimeError("startup failed")
 base=ready()
 def upload():return u.urlopen(u.Request(base+"/api/models",data=source,headers={"content-type":"application/octet-stream","x-filename":"Recovery.stl"}),timeout=45).status
 with concurrent.futures.ThreadPoolExecutor() as pool:
  first=pool.submit(upload)
  for _ in range(100):
   if first.done():raise RuntimeError(first.result())
   if subprocess.run(["docker","exec",name,"test","-f","/tmp/test-only-import-paused"]).returncode==0:break
   time.sleep(.1)
  else:raise RuntimeError("did not reach fsync")
  docker("kill","--signal=KILL",name)
  try:first.result()
  except OSError:pass
  else:raise RuntimeError("upload unexpectedly completed")
 docker("start",name);base=ready()
 assert json.load(u.urlopen(base+"/api/models"))==[]
 assert upload()==201
 records=json.load(u.urlopen(base+"/api/models"));assert len(records)==1
 got=u.urlopen(base+"/api/models/"+str(records[0]["id"])+"/download").read()
 assert got==source
 listing=docker("exec",name,"find","/var/lib/printhoarder/models","-mindepth","1","-printf","%y %P\n").splitlines()
 print("entries=1 sha256="+hashlib.sha256(got).hexdigest(),"storage:",listing,flush=True)
 assert len(listing)==2 and sum(x.startswith("f ") for x in listing)==1
finally:docker("rm","-fv",name)
