"""Reject RPM install paths or transaction hooks outside isolation."""
import subprocess,sys
def query(*args):
    return subprocess.check_output(['rpm','-qp']+list(args)+[sys.argv[1]],universal_newlines=True)
name=query('--qf','%{NAME}').strip()
assert name in ('nginx-sw64-smoke','sw64-toolchain-smoke'),name
assert query('--qf','%{ARCH}').strip()=='sw_64'
allowed='/opt/'+name
paths=query('-l').splitlines()
assert paths and all(p==allowed or p.startswith(allowed+'/') for p in paths),paths
for flag in ('--scripts','--triggers'):
    hooks=query(flag).strip()
    assert not hooks,('Package has transaction scripts/triggers',hooks)
for tag in ['CONFLICTNAME','OBSOLETENAME','PROVIDENAME']:
    vals=query('--qf','[%{'+tag+'}\n]').splitlines()
    if tag=='PROVIDENAME':
        assert all(v==name or v.startswith(name+'(') for v in vals),vals
    else:assert not vals or vals==['(none)'],vals
print('RPM ISOLATION PASS:',name,'sw_64;',len(paths),'paths;',allowed)
print(query('--qf','%{NAME} %{VERSION}-%{RELEASE} %{ARCH}\n'))

