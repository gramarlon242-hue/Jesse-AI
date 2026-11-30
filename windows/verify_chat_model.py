from pathlib import Path
import os, tempfile, time, subprocess
from jesse.__main__ import App
from jesse.store import Store
from jesse.desktop_setup import LARGE
import runpy
build=runpy.run_path("windows/build.py")
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    rt=root/"llama";rt.mkdir()
    archive=root/"runtime.zip"
    build["verified_download"](archive,build["LLAMA_URL"],build["LLAMA_SHA256"],None)
    from zipfile import ZipFile
    with ZipFile(archive) as z:z.extractall(rt)
    runtime=next(rt.rglob("llama-server.exe"))
    d=root/"data";d.mkdir()
    Store(d/"jesse.sqlite3").write("INSERT OR REPLACE INTO settings VALUES('large_chat','1')")
    with App(0,d,None,desktop=True,local_runtime=runtime) as app:
        print("CPU",app.hardware["cpu"],"RAM",app.hardware["ram_bytes"],"free",app.hardware["free_bytes"],flush=True)
        assert app.setup.preferred==LARGE,app.setup.preferred
        end=time.monotonic()+750
        while not app.setup.connection():
            state=app.setup.status()
            assert state["state"]!="failed" and time.monotonic()<end,state
            print(state["detail"],flush=True)
            time.sleep(10)
        assert app.setup.model==LARGE,app.setup.status()
        chat="a"*32
        for i in range(12):
            t="seed"+str(i)
            prompt=("De uitleencode voor project Maan is MAU-417." if i==0 else "De vergadering staat in ons rooster.")
            if i==1:prompt="Correctie: de uitleencode voor Maan is nu BEX-816."
            app.store.submit(t,chat,prompt,None)
            app.store.finish(t,chat,"Dat is genoteerd.",None)
        task=app.engine.submit(chat,"Wat is de huidige uitleencode van Maan? Geef alleen de code.",None,"auto",None)
        end=time.monotonic()+150
        while time.monotonic()<end:
            row=app.store.query("SELECT state,model,detail FROM tasks WHERE id=?",task)[0]
            if row["state"] in ("done","failed"):break
            time.sleep(.3)
        text=app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' ORDER BY id DESC LIMIT 1",chat)[0]["text"]
        print(row,text,flush=True)
        assert row["state"]=="done" and row["model"]=="Qwen3.5-9B" and "BEX-816" in text
