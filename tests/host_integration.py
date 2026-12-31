import json, pathlib, subprocess, tempfile
app = pathlib.Path(__file__).resolve().parents[1] / "app"
with tempfile.TemporaryDirectory() as td:
    f = pathlib.Path(td) / "source.txt"
    f.write_text("hello world", encoding="utf-8")
    req = {"edits":[{"offset":6,"remove":5,"insert":"Blood"}]}
    p = subprocess.run([str(app),"edit-file",str(f)],input=json.dumps(req),text=True,capture_output=True,check=True,timeout=10)
    assert json.loads(p.stdout) == {"ok":True,"error":"","text":"hello Blood","edits_applied":1,"bytes_removed_total":5,"bytes_inserted_total":5,"result_len":11,"size_delta":0}
    assert f.read_text(encoding="utf-8") == "hello world"
    p = subprocess.run([str(app),"edit-file",str(f.parent/"absent")],input=json.dumps(req),text=True,capture_output=True,timeout=10)
    assert p.returncode == 1
print("host integration: read-only real file edit passed")
