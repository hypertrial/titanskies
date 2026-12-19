import urllib.request, json, os
def get(url, out=None):
    try:
        req=urllib.request.Request(url, headers={"User-Agent":"fdcf-census"})
        data=urllib.request.urlopen(req, timeout=45).read().decode("utf-8","replace")
        if out:
            os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
            open(out,"w").write(data)
        print("OK", url, len(data))
        return data
    except Exception as e:
        print("FAIL", url, e)
        return ""
# Satpy readers
for p in ["satpy/etc/readers/abi_l2_nc.yaml","satpy/etc/readers/abi_l1b_nc.yaml","satpy/etc/readers/goes-imager_nc.yaml"]:
    get(f"https://raw.githubusercontent.com/pytroll/satpy/main/{p}", f"satpy/{p.split('/')[-1]}")
# list satpy readers dir via api (not search)
get("https://api.github.com/repos/pytroll/satpy/contents/satpy/etc/readers", "satpy/readers_listing.json")
# goes2go
for repo in ["Unidata/goes2go"]:
    get(f"https://api.github.com/repos/{repo}/contents/", f"goes2go_listing.json")
    get(f"https://raw.githubusercontent.com/{repo}/main/README.md", "goes2go_README.md")
