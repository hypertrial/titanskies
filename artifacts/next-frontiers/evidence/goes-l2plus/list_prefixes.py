import urllib.request, urllib.parse, xml.etree.ElementTree as ET, json, pathlib
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
def list_page(bucket,prefix='',delimiter='/',token=None,maxkeys=1000):
    q={'list-type':'2','prefix':prefix,'delimiter':delimiter,'max-keys':str(maxkeys)}
    if token: q['continuation-token']=token
    url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
    with urllib.request.urlopen(url,timeout=30) as r:
        data=r.read(); status=r.status
    root=ET.fromstring(data)
    prefixes=[e.text for e in root.findall('.//s:CommonPrefixes/s:Prefix',NS)]
    keys=[(e.findtext('s:Key','',NS), e.findtext('s:Size','',NS), e.findtext('s:ETag','',NS)) for e in root.findall('.//s:Contents',NS)]
    trunc=root.findtext('s:IsTruncated','false',NS)=='true'
    tok=root.findtext('s:NextContinuationToken','',NS) if trunc else None
    return prefixes,keys,trunc,tok,url
out={}
for bucket in ['noaa-goes19','noaa-goes18']:
    # root prefixes
    p,k,t,tok,url=list_page(bucket,'','/')
    prods=[x for x in p if x.startswith('ABI-L2-') or x.startswith('ABI-L1b-')]
    out[bucket]={'root_prefixes':p,'abi_l2_plus':prods}
    print(bucket, len(p), prods)
    pathlib.Path(f'list_{bucket}_root.json').write_text(json.dumps(out[bucket],indent=2))
print(json.dumps(out,indent=2)[:8000])
