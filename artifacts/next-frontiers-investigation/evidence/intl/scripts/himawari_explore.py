import json, urllib.request, urllib.parse, xml.etree.ElementTree as ET
UA={"User-Agent":"TitanSkies-LaneC/1.0"}
def lst(bucket,prefix,delimiter="/"):
    q=urllib.parse.urlencode({"list-type":"2","prefix":prefix,"delimiter":delimiter,"max-keys":50})
    u=f"https://{bucket}.s3.amazonaws.com/?{q}"
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60) as r: body=r.read()
    root=ET.fromstring(body); ns="{http://s3.amazonaws.com/doc/2006-03-01/}"
    cps=[c.findtext(f"{ns}Prefix") for c in root.findall(f"{ns}CommonPrefixes")]
    keys=[(c.findtext(f"{ns}Key"), c.findtext(f"{ns}Size")) for c in root.findall(f"{ns}Contents")]
    return u, root.findtext(f"{ns}KeyCount"), cps, keys
for bucket,prefix in [
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2022/"),
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2023/"),
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2023/01/"),
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2024/"),
 ("noaa-himawari8","AHI-L2-FLDK-Clouds/2022/12/"),
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2022/12/"),
 ("noaa-himawari9","AHI-L2-FLDK-Clouds/2023/06/15/"),
]:
    u,kc,cps,keys=lst(bucket,prefix)
    print(bucket,prefix,"KeyCount",kc,"prefixes",cps[:14],"keys",keys[:3],flush=True)
