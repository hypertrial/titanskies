import urllib.request, urllib.parse, json, os, re
hits=[
 ("NCAR/lrose-core","codebase/apps/ingest/src/GoesRnetCDF2Mdv/GoesRnetCDF2Mdv.cc"),
 ("isheetasnh/wildfire-detection","stream_api_data.py"),
 ("isheetasnh/wildfire-detection","data-experiments/read_data.py"),
 ("isheetasnh/wildfire-detection","data-experiments/stream_data.py"),
 ("ForczykResearch/Goes16","SRC/ReadL2Fire.m"),
 ("ForczykResearch/Goes16","SRC/ReadManyL2FireFiles.m"),
 ("ksharonin/kerchunkC","code/jupyter/sliderule_testing.ipynb"),
 ("mmidzik/goes-fdc-catalog","catalog/goes-18-fdcc/collection.json"),
 ("cedardevs/onestop-test-data","GOES/collections/C01520.xml"),
 ("jretz/peri-scribe","src/peri_scribe/presentation/index.py"),
 ("jretz/peri-scribe","src/peri_scribe/kml/builder.py"),
 ("jretz/peri-scribe","src/peri_scribe/kml/prepared_inputs.py"),
 ("jretz/peri-scribe","src/peri_scribe/presentation/selection.py"),
]
os.makedirs("raw_hits",exist_ok=True)
log=open("fetch_hits.log","w")
for repo,path in hits:
    url=f"https://raw.githubusercontent.com/{repo}/HEAD/{urllib.parse.quote(path)}"
    outname=repo.replace("/","__")+"__"+path.replace("/","__")
    try:
        req=urllib.request.Request(url, headers={"User-Agent":"fdcf-census"})
        data=urllib.request.urlopen(req, timeout=30).read().decode("utf-8","replace")
        open(f"raw_hits/{outname}","w").write(data)
        # context lines
        log.write(f"\n## {repo} :: {path} :: {url} bytes={len(data)}\n")
        lines=data.splitlines()
        for i,l in enumerate(lines):
            if any(k in l for k in ["minimum_fire","FDCF","FDCC","ABI-L2-FDC","fire_radiative","FireRadiative","minimumFire"]):
                for j in range(max(0,i-3), min(len(lines), i+4)):
                    log.write(f"{j+1}: {lines[j][:250]}\n")
                log.write("---\n")
        print(repo,path,len(data))
    except Exception as e:
        log.write(f"\n## {repo} :: {path} FAILED {e}\n"); print(repo,path,"FAIL",e)
log.close()
