# API 契约变更记录

_记录 `docs/api/` 下全部契约变更（[openapi.yaml](openapi.yaml) · [websocket-事件.md](websocket-事件.md)）。规则见[项目规范](../plan/00-项目规范.md)「API 契约规范」：开发 agent 不得直接修改契约；修订走 `feat/api/b<批次>-<主题>` 分支并经审查循环，合并后在此登记，双端同步。_

---

## 📋 条目格式

每个版本一个条目，新条目置顶；版本号与 `openapi.yaml` 的 `info.version` 一致：

```text
## [版本] - 日期 · 批次 bN · 影响端 frontend|backend|both
- 操作人：<契约任务的执行者或分支名>
- 变更摘要：
  - <新增|修改|废弃> <文件与位置>：<内容一句话>
- 影响说明：<双端需要做什么适配，无则写"无">
```

---

## [0.6.0] - 2026-11-02 · 批次 5 · both

- 操作人：b5api（分支 `feat/api/b5-admin-domain`，worktree `.worktree/b5api`；规格：[管理域契约全案及 §3.9、§3.10](../plan/05-管理域.md)、[管理契约细则](../plan/05-管理域-管理契约细则.md)）。本条为待审契约增量，不代表已冻结或业务已实施。
- 新增：管理域 18 operation / 16 path、18 个管理 schema、`admin` tag；60xx 兑现导入文件整体解析错误 `6001`；`ModerationStatus` 沿用 `handled`。学校导入为 csv/xlsx 单文件 ≤2 MiB，不适用图片五件套；图片上传限制不变。
- 修订：`3002` 注明管理员 restore 动作；标签规划的 admin 更新为已建立；`1003` 覆盖黑名单和 tv 不符。已登记 jti 命中黑名单先返回 `401/1003`，未登记或 Redis 降级时先检查 status（封禁 `403/2006`）再检查 tv（不一致 `401/1003`）；WS 同序。
- 修订：会话创建对不存在、不可发起、异校及墓碑统一完整 `404/9002`，列表过滤墓碑及 suspended，历史消息按本人准入、成员和四态授权；pending 只读、写 `9003`，本人未认证 `403/1004`，撤销期对端 `404/9002`。历史分页 data 内联 required boolean `can_write`，不新增 schema 或路径；每次写仍独立授权。
- 修订：本人已认证的订单参与者可读旧校历史，非成员不可读；订单快照、角色和时间线脱敏；已有五订单写入口本人未认证 `403/1004`，本人迁校、对端不符合条件、状态冲突及 1213/1205 的 `409/9003` 统一「订单当前不可操作，请稍后刷新重试」。强制下架期间冻结支付，恢复后按状态恢复。创建订单变价使用独立固定文案，其他锁冲突使用系统繁忙文案。
- 追加四个跨域 schema `OrderProductSnapshot`、`OrderActor`、`OrderReview`、`PublicReviewItem` 与一个订单封面 GET；订单列表、创建、详情、完成、取消、评价及主页评价均换匿名投影。新增必填 `expected_price`，商品详情新增 `fresh` 参数及权威重读、缓存和事件规则；旧客户端必须停用并同步升级。旧单快照 unavailable/null，不用当前商品回填；直接图片 ID 按用途与关联资源授权，封面仅授权本单参与者，保留原始字节及 EXIF 风险提示。
- 修订公共可空对象引用：在允许 null 的属性处内联原有 shape，保留非空组件及原属性 optional/required；可空枚举显式包含 null。旧订单字段按匿名新形态替换；`ReviewItem` 保留历史组件但不用于新订单和主页评价响应。
- `websocket-事件.md` v0.2.0 → v0.3.0：握手五步 status 先 tv；会话四态和逐 SID 门控取代裸房间广播；pending 双向禁止新授权消息、已读及 presence 提交，Redis 在线键维护与请求者 `message:error` 独立，其他获授权会话不受影响。已合法交传输层的旧帧可能晚到；在线信息无有效实时值时未知，已收到的信号仅能按本机接收时间显示历史观测，不作为当前状态或授权依据；不新增事件或载荷。
- T1 定点修订：认证审核 reject 分支显式声明必填 reason，确保生成类型与 OAS 同约束；管理操作 422 示例改为自身字段并补公共逐键消息与条件，不改变历史共享响应；支付状态和普通图片成功读取声明源站 `private, no-store`、代理/浏览器门禁，普通图片的 Range、条件请求先授权或禁用；`AdminUserItem` 顶层闭合以排除联系方式和历史审计等额外字段。均为契约约束，非实际服务实现或泄露结论。
- T1 同源复审定点修订：用户封禁/解封与撤证两条成功响应的 `data` 分别内联与 `AdminUserItem` 相同的闭合业务投影，并仅在直接 `data` 加入可选 `degraded: boolean`、`degraded_reason: string`；不要求故障时必须携带，不扩展列表 `items`，不开放联系方式或历史审计字段。由于 OAS 3.0 已闭合组件不能以外层 allOf 叠字段，业务字段复制并在自检中断言与列表项一致；未新增组件。
- 补审定点修订：创建订单的 409 响应说明补全独立变价及锁冲突文案，保留商品状态 3001；五订单入口 409 说明统一已认证本人迁校、对端不满足条件、状态冲突与锁冲突的 9003 文案，并保留本人未认证先 403/1004 及评价超窗 4001；历史消息和已读 404 说明补墓碑及 suspended 已认证对端，同时区分本人未认证先 403/1004。仅同步既有语义，未改 schema 或示例。
- 用户选择处理的建议：订单列表两条不同订单的示例编号去重，保留新旧快照；WS 恢复 `client_msg_id` 本地回执对账及非服务端幂等/去重/离线重放边界，补回允许自动重连时的退避推荐，并明确服务端主动断开遵循 b5 权威身份探测分支。仅修示例与文字，不新增事件、机制或幂等保证。
- 示例文案修订：订单封面 200 描述使用已有 available 样例订单 1001，避免与列表中 unavailable 的订单 12 混淆；PNG 仍仅为原图是 PNG 时的条件例，不改变权限、状态或图片内容。
- 双端影响：前端须重新生成类型、升级 mock、订单确认与匿名展示、图片鉴权和会话/在线状态；后端须实现管理域及快照/价格/授权、会话与 E1 门控。契约任务独立审查、用户确认及单 SHA 冻结后方可作为开发基线。


<details>
<summary>契约自检证据及可复现命令（在 b5api 工作树根目录执行）</summary>

工具均为已有安装：Node v26.13.0、@redocly/openapi-core 1.34.21（内含 @redocly/ajv 8.11.2）、Python 3.12、PyYAML 6.0.3、jsonschema 4.26.0、openapi-typescript 7.13.0。未安装依赖。以下命令的绝对依赖解析为主仓已有 `campus_frontend/node_modules`；环境变化时路径及版本须重新核验。

结果：Redocly 结构、引用及所有配置的媒体/参数/schema 示例规则 0 项；OAS 非法类型、未解析引用、嵌套 required 负控均被拒。另以 OAS nullable/enum 交集转换、Draft 4 实例校验和格式校验递归检查 361 处示例（320 容器、41 schema），0 错；nullable、嵌套 required/enum、快照两态、确认价十进制、条件必填正负控均符合预期。新增生成类型的 reject 缺 reason 编译负控和合法 reject/approve 正控，以及 AdminUserItem 正例和联系方式、历史审计字段负控。此为契约静态验证，不是数据库/WS 或业务功能实测。

```bash
node <<'NODE'
const path=require('path'), fs=require('fs'), {createRequire}=require('module');
const corePath=path.resolve('../../campus_frontend/node_modules/.pnpm/@redocly+openapi-core@1.34.21_supports-color@10.2.2/node_modules/@redocly/openapi-core/lib/index.js');
const core=require(corePath), req=createRequire(corePath), YAML=req('js-yaml');
(async()=>{
 const config=await core.createConfig({extends:[],rules:{struct:'error','no-unresolved-refs':'error','no-invalid-media-type-examples':'error','no-invalid-schema-examples':'error','no-invalid-parameter-examples':'error'}});
 const input=fs.readFileSync('docs/api/openapi.yaml','utf8'), original=YAML.load(input);
 const lint=async x=>core.lintFromString({source:JSON.stringify(x),absoluteRef:path.resolve('docs/api/openapi.yaml'),config});
 let p=await lint(original);console.log('baseline findings',p.length);if(p.length)throw Error('baseline invalid');
 const bad=structuredClone(original);bad.components.securitySchemes.bearerAuth.type='wrong';p=await lint(bad);console.log('negative OAS structural findings',p.length,p.slice(0,1).map(x=>x.message));if(!p.some(x=>x.ruleId==='struct'))throw Error('struct negative missed');
 const broken=structuredClone(original);delete broken.paths['/admin/certifications'].get.responses['200'].content['application/json'].example.data.items[0].applicant.role;
 p=await lint(broken);console.log('negative nested example findings',p.length,p.slice(0,1).map(x=>x.message));if(!p.some(x=>x.ruleId==='no-invalid-media-type-examples'))throw Error('nested negative missed');
 const ref=structuredClone(original);ref.components.schemas.UserSummary.properties.auth_status.$ref='#/components/schemas/DoesNotExist';p=await lint(ref);console.log('negative unresolved ref findings',p.length);if(!p.some(x=>x.ruleId==='no-unresolved-refs'))throw Error('unresolved negative missed');
})().catch(e=>{console.error(e);process.exitCode=1});
NODE
../../campus_backend/.venv/bin/python <<'PY'
import yaml,json,copy,collections,decimal,sys
from jsonschema import Draft4Validator, FormatChecker, validators
P='docs/api/openapi.yaml'
with open(P,encoding='utf-8') as f: doc=yaml.safe_load(f)
# OpenAPI 3.0 nullable is a type extension, while enum remains an intersection.
def convert(x):
 if isinstance(x,list):return [convert(v) for v in x]
 if not isinstance(x,dict):return decimal.Decimal(str(x)) if isinstance(x,float) else x
 out={k:convert(v) for k,v in x.items() if k!='nullable'}
 if x.get('nullable') and 'type' in out:
  t=out['type'];out['type']=([t,'null'] if isinstance(t,str) else list(t)+(['null'] if 'null' not in t else []))
 return out
root=convert(doc)
def mult(v,m,instance,schema):
 if isinstance(instance,(int,float,decimal.Decimal)) and not isinstance(instance,bool):
  a=decimal.Decimal(str(instance)); b=decimal.Decimal(str(m))
  if b and a%b: yield __import__('jsonschema').exceptions.ValidationError(f'{instance} not multiple of {m}')
V=validators.extend(Draft4Validator,{'multipleOf':mult})
def resolve(ref):
 assert ref.startswith('#/'),ref
 x=root
 for k in ref[2:].split('/'):x=x[k.replace('~1','/').replace('~0','~')]
 return x
def deref(x):
 seen=set()
 while isinstance(x,dict) and '$ref' in x:
  ref=x['$ref'];assert ref not in seen;seen.add(ref);x=resolve(ref)
 return x
errors=[]; counts=collections.Counter()
def check(schema,val,where,kind):
 counts[kind]+=1
 sch=copy.deepcopy(schema);sch['components']=root['components']
 try:
  vv=V(sch,format_checker=FormatChecker());found=list(vv.iter_errors(val))
  for e in found:errors.append((where,'/'.join(map(str,e.absolute_path)),e.message))
 except Exception as e:errors.append((where,'validator exception',str(e)))
def crawl(x,path=()):
 if isinstance(x,list):
  for i,v in enumerate(x):crawl(v,path+(str(i),))
  return
 if not isinstance(x,dict):return
 # media types and parameters/headers: schema and example(s) share a container
 if 'schema' in x and isinstance(x['schema'],dict):
  if 'example' in x:check(x['schema'],x['example'],'/'.join(path+('example',)),'container')
  for k,e in (x.get('examples') or {}).items():
   e=deref(e)
   if isinstance(e,dict) and 'value' in e:check(x['schema'],e['value'],'/'.join(path+('examples',k)),'container')
 # schema property/component examples
 if 'example' in x and 'schema' not in x and (any(k in x for k in ['type','$ref','allOf','oneOf','anyOf','enum'])):
  sch={k:v for k,v in x.items() if k!='example'};check(sch,x['example'],'/'.join(path+('example',)),'schema')
 for k,v in x.items():
  if k not in ('example','examples'):crawl(v,path+(str(k),))
crawl(root)
print('example counts',dict(counts),'total',sum(counts.values()),'errors',len(errors))
for x in errors[:100]:print(*x,sep=' :: ')
if errors:sys.exit(1)
# Negative/positive controls against actual component schemas, including nested refs.
u=copy.deepcopy(root['components']['schemas']['UserSummary']);v={'id':1,'display_name':'小明','nickname':'小明','auth_status':'approved','role':'student','avatar':None};
for name,instance,expected in [('nullable',v,True),('nested-nonnull',{**v,'avatar':{'id':42,'url':'/api/images/42'}},True),('nested-required',{**v,'avatar':{'id':42}},False),('enum-invalid',{**v,'auth_status':'unknown'},False)]:
 sch={**u,'components':root['components']};got=V(sch,format_checker=FormatChecker()).is_valid(instance);print('control',name,'expected',expected,'actual',got);assert got==expected
ss={**root['components']['schemas']['OrderProductSnapshot'],'components':root['components']}
for name,instance,expected in [('old-unavailable',{'snapshot_state':'unavailable','title':None,'condition':None,'cover':None},True),('new-available',{'snapshot_state':'available','title':'键盘','condition':'good','cover':{'url':'/api/images/order-covers/12'}},True),('available-null-cover',{'snapshot_state':'available','title':'键盘','condition':'good','cover':None},False),('unavailable-with-title',{'snapshot_state':'unavailable','title':'键盘','condition':None,'cover':None},False)]:
 got=V(ss,format_checker=FormatChecker()).is_valid(instance);print('control',name,'expected',expected,'actual',got);assert got==expected
price=root['components']['schemas']['OrderCreateInput']['properties']['expected_price']
for token,expected in [('1.000',True),('1.2300',True),('1.23e0',True),('1.001',False),('1.0000000000000001',False),('0.0100000000000000001',False)]:
 got=V(price).is_valid(decimal.Decimal(token));print('decimal control',token,'expected',expected,'actual',got);assert got==expected
for name,instance,expected in [('CertificationReviewInput',{'action':'reject'},False),('CertificationReviewInput',{'action':'reject','reason':'不清晰'},True),('TakedownInput',{'action':'force_off'},False),('TakedownInput',{'action':'restore'},True),('SchoolUpsertInput',{'name':'学校','multi_campus':True},False),('SchoolUpsertInput',{'name':'学校','multi_campus':False},True)]:
 sch={**root['components']['schemas'][name],'components':root['components']};got=V(sch,format_checker=FormatChecker()).is_valid(instance);print('input control',name,instance,'expected',expected,'actual',got);assert got==expected
PY
../../campus_frontend/node_modules/.bin/openapi-typescript docs/api/openapi.yaml --output /tmp/b5api-final-types.ts
../../campus_frontend/node_modules/.bin/tsc --noEmit --skipLibCheck --ignoreConfig /tmp/b5api-final-types.ts
# 同时测试合法请求和有断言的负控；若缺 reason 不报错，tsc 会拒绝多余的 expect-error。
cat > /tmp/b5api-t1-input-control.ts <<'TS'
import type { components } from './b5api-final-types';
type I = components['schemas']['CertificationReviewInput'];
const approve: I = {action:'approve'};
const approveWithReason: I = {action:'approve', reason:'通过'};
const reject: I = {action:'reject', reason:'不清晰'};
// @ts-expect-error reject 必须有 reason
const missing: I = {action:'reject'};
void [approve, approveWithReason, reject, missing];
TS
../../campus_frontend/node_modules/.bin/tsc --noEmit --skipLibCheck --ignoreConfig /tmp/b5api-t1-input-control.ts
../../campus_backend/.venv/bin/python <<'PY'
import copy, yaml
from jsonschema import Draft4Validator, FormatChecker
with open('docs/api/openapi.yaml') as f: doc=yaml.safe_load(f)
def convert(x):
 if isinstance(x,list): return [convert(v) for v in x]
 if not isinstance(x,dict): return x
 out={k:convert(v) for k,v in x.items() if k!='nullable'}
 if x.get('nullable') and 'type' in out: out['type']=[out['type'],'null']
 return out
root=convert(doc); schema=copy.deepcopy(root['components']['schemas']['AdminUserItem']);schema['components']=root['components']
item=doc['paths']['/admin/users']['get']['responses']['200']['content']['application/json']['example']['data']['items'][0]
v=Draft4Validator(schema,format_checker=FormatChecker())
for label,value,expected in [('valid',item,True),('email',{**item,'email':'x@example.org'},False),('phone',{**item,'phone':'123'},False),('history',{**item,'last_approved_school_id':1},False),('history_state',{**item,'school_history_state':'known'},False)]:
 actual=v.is_valid(value);print(label,actual);assert actual==expected
PY
```

同源复审新增独立控制：两条完整 200 envelope 原例与降级例均通过；逐条将降级字段置非法类型及注入 email、phone、school_history_state、last_approved_school_id 均拒绝；列表 data 降级可用，列表 item 注入上述四字段或两个降级字段均拒绝。逐字段比较两处内联投影与列表项 required、业务属性一致；生成 TS 以实际 operation 响应类型检查正常/降级及非法类型、联系方式和列表 item 降级负控。14 条管理 422 的 9001 示例字段逐接口核对；两 GET 的 no-store、代理/浏览器和图片 Range/条件请求文字核对；匿名投影结构核对，且与 3e3ddd 的 OpenAPI 解析树比较：除两处响应 data 与其说明外完全一致（其余匿名合法示例由上面的递归实例脚本覆盖）。既有 reject 缺 reason 的 TS 负控及合法例在上方命令复跑。以下为新增控制的可复现命令：

```bash
../../campus_backend/.venv/bin/python <<'PY'
import copy, yaml
from jsonschema import Draft4Validator, FormatChecker
with open('docs/api/openapi.yaml', encoding='utf8') as f: doc=yaml.safe_load(f)
def convert(x):
    if isinstance(x,list): return [convert(v) for v in x]
    if not isinstance(x,dict): return x
    r={k:convert(v) for k,v in x.items() if k!='nullable'}
    if x.get('nullable') and 'type' in r: r['type']=[r['type'],'null']
    return r
root=convert(doc)
def check(schema, value, want, label):
    schema=convert(copy.deepcopy(schema)); schema['components']=root['components']
    errors=list(Draft4Validator(schema,format_checker=FormatChecker()).iter_errors(value))
    got=not errors
    print(label,got)
    assert got == want, (label,[(list(e.path),e.message) for e in errors])
paths=[('/admin/users/{id}/status','patch'),('/admin/users/{id}/certification/revoke','post')]
base=doc['components']['schemas']['AdminUserItem']
for path,method in paths:
    media=doc['paths'][path][method]['responses']['200']['content']['application/json']
    schema=media['schema']; data=schema['allOf'][1]['properties']['data']
    assert data['additionalProperties'] is False and data['required']==base['required']
    assert {k:v for k,v in data['properties'].items() if k not in ('degraded','degraded_reason')}==base['properties']
    assert set(data['properties'])==set(base['properties'])|{'degraded','degraded_reason'}
    ex=media['example']; tag=method+' '+path
    check(schema,ex,True,tag+' original')
    degraded=copy.deepcopy(ex);degraded['data'].update(degraded=True,degraded_reason='Redis 不可用')
    check(schema,degraded,True,tag+' degraded')
    for field,value in [('degraded','true'),('degraded_reason',123),('email','x@example.org'),('phone','123'),('school_history_state','known'),('last_approved_school_id',1)]:
        bad=copy.deepcopy(ex);bad['data'][field]=value;check(schema,bad,False,tag+' '+field)
listmedia=doc['paths']['/admin/users']['get']['responses']['200']['content']['application/json']
list_schema=listmedia['schema']; ex=listmedia['example']; de=copy.deepcopy(ex);de['data'].update(degraded=True,degraded_reason='Redis 不可用')
check(list_schema,ex,True,'list original');check(list_schema,de,True,'list degraded data')
for field,value in [('email','x@example.org'),('phone','123'),('school_history_state','known'),('last_approved_school_id',1),('degraded',True),('degraded_reason','x')]:
    bad=copy.deepcopy(ex);bad['data']['items'][0][field]=value;check(list_schema,bad,False,'list item '+field)
expected={('get','/admin/certifications'):'status',('post','/admin/certifications/{id}/review'):'reason',('get','/admin/users'):'school_id',('patch','/admin/users/{id}/status'):'action',('get','/admin/products'):'moderation_status',('post','/admin/products/{id}/takedown'):'action',('delete','/admin/products/{id}'):'reason',('post','/admin/schools'):'name',('put','/admin/schools/{id}'):'merge_campus_id',('post','/admin/categories'):'sort_order',('put','/admin/categories/{id}'):'status',('post','/admin/schools/import'):'file',('get','/admin/stats/trend'):'days',('get','/admin/logs'):'operator_id'}
seen=set()
for p,ops in doc['paths'].items():
    if not p.startswith('/admin/'):continue
    for method,op in ops.items():
        if method not in ('get','post','patch','put','delete') or '422' not in op.get('responses',{}):continue
        seen.add((method,p));media=op['responses']['422']['content']['application/json']; examples=([media['example']] if 'example' in media else [])+[v['value'] for v in media.get('examples',{}).values()]
        fields=[v['data']['fields'] for v in examples if v['code']==9001];assert len(fields)==1 and set(fields[0])=={expected[(method,p)]}
assert seen==set(expected);print('422 expected fields',len(seen))
for p in ['/orders/{id}/pay-status','/images/{id}']:
    op=doc['paths'][p]['get']; assert op['responses']['200']['headers']['Cache-Control']['example']=='private, no-store'; desc=op['description'];assert '代理/CDN' in desc and '浏览器' in desc and 'network-only' in desc
    if p.startswith('/images'):assert 'Range' in desc and '条件请求' in desc and '206' in desc and '304' in desc
    print('cache authorization',p,'OK')
cs=doc['components']['schemas'];assert set(cs['OrderActor']['properties'])=={'label'};assert set(cs['PublicReviewItem']['properties'])=={'rating','content','created_at','reviewer'}
assert cs['PublicReviewItem']['properties']['reviewer']['enum']==['买家'];assert set(cs['OrderProductSnapshot']['properties'])=={'snapshot_state','title','condition','cover'}
for n in ('OrderSummary','OrderDetail'):assert 'buyer' not in cs[n]['properties'] and 'seller' not in cs[n]['properties']
print('anonymous projection OK; example recursion separately tested')
methods={'get','post','put','delete','patch','options','head','trace'}
ops=[(p,m,o) for p,v in doc['paths'].items() for m,o in v.items() if m in methods];admins=[(p,m,o) for p,m,o in ops if p.startswith('/admin/')]
ids=[o['operationId'] for p,m,o in ops];assert len(ids)==len(set(ids))
assert (len(doc['paths']),len(ops),len(cs),len({p for p,m,o in admins}),len(admins))==(53,62,74,16,18)
print('counts paths/operations/schemas/admin paths/admin operations',len(doc['paths']),len(ops),len(cs),len({p for p,m,o in admins}),len(admins),'unique IDs OK')
PY
cat > /tmp/b5api-t2-types.ts <<'TS'
import type { components, operations } from './b5api-final-types';
type Item = components['schemas']['AdminUserItem'];
type Status = operations['setAdminUserStatus']['responses'][200]['content']['application/json'];
type Revoke = operations['revokeAdminUserCertification']['responses'][200]['content']['application/json'];
const item: Item = {id:21,username:'lin',student_no:'1',nickname:'林',display_name:'林',school:null,campus:null,role:'student',auth_status:'unverified',status:'active',product_count:0,order_count:0,created_at:'2026-10-20T10:00:00+08:00'};
const status: Status={code:0,message:'ok',data:item};
const statusDegraded: Status={code:0,message:'ok',data:{...item,degraded:true,degraded_reason:'Redis'}};
const revoke: Revoke={code:0,message:'ok',data:item};
const revokeDegraded: Revoke={code:0,message:'ok',data:{...item,degraded:true,degraded_reason:'Redis'}};
// @ts-expect-error bad degraded type
const badStatus: Status={code:0,message:'ok',data:{...item,degraded:'true'}};
// @ts-expect-error bad reason type
const badRevoke: Revoke={code:0,message:'ok',data:{...item,degraded_reason:42}};
// @ts-expect-error contacts are not data
const badData: Revoke={code:0,message:'ok',data:{...item,email:'x'}};
// @ts-expect-error data metadata is not a list item
const badItem: Item={...item,degraded:true};
void [status,statusDegraded,revoke,revokeDegraded,badStatus,badRevoke,badData,badItem];
TS
../../campus_frontend/node_modules/.bin/tsc --noEmit --skipLibCheck --ignoreConfig /tmp/b5api-t2-types.ts
```

以下补审自检及其命令保留为 `d79471e` 候选的历史证据；当前建议修订已改变一个订单号和 WS 文字，不能直接在当前树运行其中的旧树等价断言，当前树请用后面的建议自检命令。

补审自检：在本 worktree 复跑上面两段命令，Redocly 检查及其三项负控通过，361 处示例零错，生成 TS 与 tsc 控制通过；下述 PyYAML 全树比较断言相对 `d6f16ea8bab237eb0e276ef0c1de34364a8fda21` 恰好只有指定八处 response description 改变，并核对各文案、未改示例、本人认证先序、评价 4001 和 74 个 schema。WS 相对该候选不变。此为静态检查，不代表真实业务或依赖实测。

```bash
../../campus_backend/.venv/bin/python <<'PY'
import copy, subprocess, yaml
sha='d6f16ea8bab237eb0e276ef0c1de34364a8fda21'
old=yaml.safe_load(subprocess.check_output(['git','show',sha+':docs/api/openapi.yaml']))
with open('docs/api/openapi.yaml',encoding='utf-8') as f: new=yaml.safe_load(f)
locations=[('/orders','post','409')]+[(f'/orders/{{id}}/{p}',m,'409') for p,m in [('pay-intent','post'),('pay-status','get'),('complete','post'),('cancel','post'),('review','post')]]+[(f'/conversations/{{id}}/{p}',m,'404') for p,m in [('messages','get'),('read','post')]]
for path,method,code in locations:
    a=old['paths'][path][method]['responses'][code];b=new['paths'][path][method]['responses'][code]
    assert a['description']!=b['description'],(path,method,code)
    a['description']=b['description']
    print('allowed description',method,path,code)
assert old==new,'unexpected OpenAPI tree change outside 8 descriptions'
print('PyYAML full tree: exactly eight response descriptions changed')
create=new['paths']['/orders']['post']['responses']['409'];d=create['description']
for token in ['3001','9003','商品价格已变化，请刷新后重新确认','1213/1205','系统繁忙，请稍后重试','自购','管理员']:
    assert token in d,token
examples=create['content']['application/json']['examples']
assert examples['price_changed']['value']=={'code':9003,'message':'商品价格已变化，请刷新后重新确认','data':None}
assert examples['busy']['value']=={'code':9003,'message':'系统繁忙，请稍后重试','data':None}
assert all(examples[k]['value']['code']==3001 for k in ['product_locked','product_sold','product_off_sale'])
for path,method,_ in locations[1:6]:
    op=new['paths'][path][method]; r=op['responses']['409'];d=r['description']
    for token in ['本人已认证','不在订单学校','对端未认证','状态冲突','管理员无交易能力','1213/1205','9003','订单当前不可操作，请稍后刷新重试','本人未认证','403/1004']:
        assert token in d,(path,token)
    ex=r['content']['application/json']['examples']
    for value in ex.values():
        value=value['value']
        if value['code']==9003: assert value=={'code':9003,'message':'订单当前不可操作，请稍后刷新重试','data':None}
    assert '403' in op['responses']
    if path.endswith('/review'):
        assert '4001' in d and ex['window_expired']['value']=={'code':4001,'message':'评价期已过','data':None}
for path,method,_ in locations[6:]:
    op=new['paths'][path][method];r=op['responses']['404'];d=r['description']
    for token in ['会话不存在','非会话双方','墓碑','suspended','已认证对端','404/9002','本人未认证','403/1004']:assert token in d,(path,token)
    assert r['content']['application/json']['example']=={'code':9002,'message':'会话不存在','data':None}
    assert '403' in op['responses']
print('8 descriptions and unchanged examples, 403/1004 precedence, review 4001: OK')
assert len(new['components']['schemas'])==74
print('schema count 74; all components unchanged')
PY
git diff --quiet d6f16ea8bab237eb0e276ef0c1de34364a8fda21 -- 'docs/api/websocket-事件.md'
git diff --check
```

以下建议自检保留为 `7b019a3` 候选的历史证据；当前树另修改了封面 200 描述，不能直接运行其中的旧全树等价断言，请改用后面的当前树对照命令。

建议自检：以下命令对比候选 `d79471e780b3d1fb6d8a05dc6e5de15a6e2d36af`，PyYAML 全树仅一个订单号值改变；断言分页两条不同 ID、不同且格式正确的编号和可用/历史两态，473 个本地引用均解析。WS 删除三段新增文字后与候选逐字一致，新增段覆盖退避、主动断开权威探测四分支和失败保持断开、消息 ID 的对账及非幂等边界。复跑上方最初两段 Redocly/示例/类型命令：0 finding，361 示例零错，TS 及正负控通过。仅作契约静态验证。

```bash
../../campus_backend/.venv/bin/python <<'PY'
import re, subprocess, yaml
from pathlib import Path
sha='d79471e780b3d1fb6d8a05dc6e5de15a6e2d36af'
old=yaml.safe_load(subprocess.check_output(['git','show',sha+':docs/api/openapi.yaml']))
with open('docs/api/openapi.yaml',encoding='utf-8') as f: new=yaml.safe_load(f)
items=new['paths']['/orders']['get']['responses']['200']['content']['application/json']['example']['data']['items']
assert len(items)==2 and len({x['id'] for x in items})==2 and len({x['order_no'] for x in items})==2
assert [x['product']['snapshot_state'] for x in items]==['available','unavailable']
assert all(re.fullmatch(r'ORD[0-9]{14}[A-F0-9]{6}',x['order_no']) for x in items)
assert items[1]['order_no']=='ORD20261025103000A1B2C4'
prior=old['paths']['/orders']['get']['responses']['200']['content']['application/json']['example']['data']['items']
assert prior[1]['order_no'] != items[1]['order_no']
prior[1]['order_no']=items[1]['order_no']
assert old==new,'OpenAPI differs outside one example order_no'
print('OpenAPI tree: exactly one order number value changed; page IDs and formatted order numbers unique; both snapshot states retained')
refs=[]
def walk(x):
    if isinstance(x,list):
        for v in x: walk(v)
    elif isinstance(x,dict):
        if '$ref' in x:
            ref=x['$ref'];assert ref.startswith('#/');t=new
            for part in ref[2:].split('/'):t=t[part.replace('~1','/').replace('~0','~')]
            refs.append(ref)
        for v in x.values():walk(v)
walk(new);assert len(refs)==473;print('all',len(refs),'local refs resolve')
ws=Path('docs/api/websocket-事件.md').read_text(encoding='utf-8')
oldws=subprocess.check_output(['git','show',sha+':docs/api/websocket-事件.md']).decode()
added=[
'- 对允许自动重连的断线，推荐 `reconnection: true`、`reconnectionDelay: 1000`、`reconnectionDelayMax: 10000`（退避从 1 秒至最多 10 秒）；身份或认证不允许时不得盲目重连。\n',
'- 服务端主动断开 `io server disconnect` 不自动重连：暂停聊天并以 `GET /api/users/me` 权威探测。`401/1003` 按令牌失效处理；`403/2006` 按封禁处理；200 且未认证时以完整 profile 更新持久状态并引导认证、保持断开；200 且账号正常、角色为 student、已认证才受控重连一次。网络错误、超时、5xx 或非法响应保持断开并提示可重试，不推断封禁、不清 token、不盲目重连；并发探测、旧回包和重复断连不得触发重复重连或覆盖新身份。\n',
'`client_msg_id` 由客户端生成（推荐 UUID），仅用于单条消息与 ack/error 的本地对账关联；不能仅凭它声称服务端幂等、去重保证或离线重放。\n\n']
for text in added:
    assert ws.count(text)==1
    ws=ws.replace(text,'',1)
assert ws==oldws,'unexpected WS text difference'
print('WS exact diff: only reconnect/probe and client message ID clarification; old four-state, per-SID and REST compensation text preserved')
PY
git diff --check
```

封面示例自检：对比 `7b019a3082712c3f8ec1fd2c952d7f7ecfa5097a`，断言 OpenAPI 全树仅封面 200 描述中的 URL 变化，PNG 仍为条件例；列表 1001 为 available 且封面指向该路径，12 为 unavailable 且封面 null。WS 逐字不变，62 operation / 53 path / 74 schema 不变。重跑本节最初两段 Redocly、递归示例与 TS 正负控，均通过；仅为静态契约检查。

```bash
../../campus_backend/.venv/bin/python <<'PY'
import subprocess, yaml
from pathlib import Path
sha='7b019a3082712c3f8ec1fd2c952d7f7ecfa5097a'
old=yaml.safe_load(subprocess.check_output(['git','show',sha+':docs/api/openapi.yaml']))
with open('docs/api/openapi.yaml',encoding='utf-8') as f: new=yaml.safe_load(f)
path='/images/order-covers/{order_id}'
a=old['paths'][path]['get']['responses']['200']; b=new['paths'][path]['get']['responses']['200']
assert a['description'].count('/api/images/order-covers/12')==1
assert b['description']==a['description'].replace('/api/images/order-covers/12','/api/images/order-covers/1001')
assert '若该单原图为 PNG' in b['description'] and '完整 PNG 原始字节' in b['description']
a['description']=b['description']
assert old==new,'unexpected OAS difference outside cover 200 description'
items=new['paths']['/orders']['get']['responses']['200']['content']['application/json']['example']['data']['items']
byid={x['id']:x for x in items};assert byid[1001]['product']['snapshot_state']=='available'
assert byid[1001]['product']['cover']['url']=='/api/images/order-covers/1001'
assert byid[12]['product']['snapshot_state']=='unavailable' and byid[12]['product']['cover'] is None
methods={'get','post','put','delete','patch','options','head','trace'}
ops=[(p,m) for p,v in new['paths'].items() for m in v if m in methods]
assert (len(ops),len(new['paths']),len(new['components']['schemas']))==(62,53,74)
assert Path('docs/api/websocket-事件.md').read_bytes()==subprocess.check_output(['git','show',sha+':docs/api/websocket-事件.md'])
print('OAS full tree differs from 7b019a only in cover 200 description; PNG conditional; available 1001 and unavailable 12 unchanged')
print('operations/paths/schemas 62/53/74; WS unchanged')
PY
git diff --check
```

生成结果已审阅：`expected_price` 必填、`can_write` 非空布尔、订单仅本人角色及快照、主页评价固定「买家」、可空对象保留原 optional/required。实算 62 operation / 53 path / 74 schema；管理域独立 18 operation / 16 path / 18 schema；operationId 无重复、473 处引用全部闭合，最终 `nullable` 加 `$ref`/`allOf` 及 nullable enum 缺 null 均为 0。旧类型产物未修改；重生成后的双端适配仍待实施和独立审查。

</details>

---

## [0.5.0] - 2026-10-26 · 批次 4 · both

- 操作人：b4api（契约增量任务 agent，分支 `feat/api/b4-chat-domain`，worktree `.worktree/b4api`；规格：[04-聊天域](../plan/04-聊天域.md)「契约增量全案」节）
- 变更摘要：
  - 新增 `openapi.yaml` 聊天域接口 4 个（`paths:`）：conversations 4——`GET /conversations`（会话列表，`last_message_at DESC, id DESC` 倒序、空会话恒排最后，`unread_count` 为本人作为接收方的未读数，Redis meta 优先回源 MySQL）、`POST /conversations`（创建或复用会话，`uk_user_pair` 幂等复用返回 200；校验链管理员 `9003` → 对端准入 `404 / 9002`（跨校 / 不存在 / 管理员 / 未认证对端统一，防探测）→ 与自己 `422 / 9001`）、`GET /conversations/{id}/messages`（历史消息分页，`created_at DESC, id DESC` 第一页为最新一页，非双方 / 不存在 `404 / 9002`）、`POST /conversations/{id}/read`（上报已读，body 可省略缺省最新消息；commit 后服务端 emit WS `conversation:read`）。
  - 40xx 之外**零新增错误码**：50xx 段定性**无专属码**（最小码面口径走到极致），聊天域全部场景复用 `1004`（未认证准入）/ `9001`（字段校验，含与自己会话、消息体校验）/ `9002`（资源不存在或无权访问，含跨校对端、非会话双方）/ `9003`（资源状态冲突，含管理员无聊天能力）；错误码表 50xx 行与分段说明同步处置。
  - 新增 `components/schemas` 6 个：请求体 `ConversationCreateInput` / `MarkReadInput`；数据体 `ChatMessagePreview` / `ConversationSummary` / `ChatMessage` / `MarkReadData`；`ChatContentType` 沿用 0.1.0 既有枚举（值域一致，未重写）。
  - 新增 `tags`：`conversations`（会话创建、列表、历史消息与已读上报）。
  - 修订：`POST /uploads` `purpose` enum 扩展 `image_message`（0.3.0 预留兑现，description 改已兑现表述，409 示例补聊天图同口径——管理员无交易能力，不能上传聊天图片）；`components/responses/Forbidden` description 语境中立化（b3 遗留 #8，只动共享组件、不改任何接口错误矩阵）；标签规划行标注批次 4 已建立聊天域部分（`conversations`；`uploads` 的 `image_message` 用途批次 4 扩展）。
  - 修订 `openapi.yaml` `GET /conversations` description（T1 建议 S-1，用户裁定返工）：排序括号注补全第三键 `id DESC`——完整口径 `ORDER BY last_message_at IS NULL ASC, last_message_at DESC, id DESC`，与批次计划 §3.1 排序口径逐字一致（仅补括号注，前句与接口行为描述未动）。
  - 修订 `openapi.yaml` tags 段 uploads 行 description（T1 建议 S-2，用户裁定本批顺手修）：预留时态「批次 2 建立商品图用途；b4 聊天图复用扩展」改为已兑现时态「商品图用途批次 2 建立；聊天图用途批次 4 扩展」，对齐同段 tags 批次建立时态风格，语义与 `POST /uploads` description 兑现表述一致。
  - `websocket-事件.md` v0.1.0 → **v0.2.0**：批次 4 定稿清单 6 项全清——①事件字段级 schema 全表（文本 1–2000 字符、`client_msg_id` ≤64 等）；②`message:error` 失败语义（码与 REST 矩阵逐字一致，不落库不推送、无部分成功）；③房间模型（connect 自动 join 全部会话房间 + `conversation:join` 幂等 no-op）；④新增 S→C `conversation:read` 事件（已读同步）；⑤图片消息 `content`(null)+`image`(ImageRef) 双字段定稿（上行 `image_id`）；⑥断线重连 REST 补偿（不做离线汇总推送）；`typing` 维持 P2 预留。
- 影响说明：
  - 双端共同：本版本即 b4 双端开发基线，契约冻结为 0.5.0（websocket 契约 v0.2.0 同批冻结，记入看板「契约冻结版本」列）；任一端发现契约缺陷 → 停手上报契约修订任务，不得私改。
  - 前端：重新生成 `src/api/types.ts`，新增 conversations 契约同构 mock 与 socket mock 回环（`src/api/socket.ts` 封装，本地回环对端支撑全程 `VITE_USE_MOCK=true` 零后端依赖）；`socket.io-client` 事件名与载荷以 websocket-事件.md v0.2.0 为源，不得硬编码散落组件；历史消息第一页为最新一页，前端反转渲染。
  - 后端：按新段实现聊天域 4 接口（字段校验双端同源独立复验、`uk_user_pair` 规范化与幂等复用、跨校防探测、会话双方门禁）+ flask-socketio 事件层（握手四步校验链、自动 join 房间、`message:error` 失败回执、已读未读实时同步、Redis 聊天库缓存降级 MySQL 权威）+ uploads `purpose=image_message` 扩展。

---

## [0.4.0] - 2026-10-24 · 批次 3 · both

- 操作人：b3api（契约增量任务 agent，分支 `feat/api/b3-order-domain`，worktree `.worktree/b3api`；规格：[03-交易域](../plan/03-交易域.md)「契约增量全案」节）
- 变更摘要：
  - 新增 `openapi.yaml` 交易域接口 10 个（`paths:`）：orders 8——`POST /orders`（下单即锁商品：Redis 锁 + DB 条件更新双保险，校验链对齐 b2 收藏先例）、`GET /orders`（bought/sold 视角 + 状态筛选分页）、`GET /orders/{id}`（详情 + 状态时间线 + 商品快照，快照不走商品可见性矩阵）、`POST /orders/{id}/pay-intent`（模拟支付，`qr_content` 固定文案，channel 缺省 wechat）、`GET /orders/{id}/pay-status`（严格前置不自动补建 + 查询即推进，恒返回 paid，前端轮询 1 秒 × 最多 10 次）、`POST /orders/{id}/complete`（确认完成，商品转 sold）、`POST /orders/{id}/cancel`（待支付直接取消 / 已支付协商取消支付记录置 refunded，商品回架）、`POST /orders/{id}/review`（买家评卖家，一单一评，30 天窗口）；users 主页 2——`GET /users/{id}`（同校主页资料 + 信誉分 + 评价统计 + 在售商品数）、`GET /users/{id}/reviews`（收到的评价分页，缓存 TTL 300s）。
  - 新增业务错误码并写入 `info.description` 错误码表：40xx 段一码——4001 评价期已过（409，订单完成后超过 30 天提交评价）；90xx 表 9003 行补「交易域状态冲突主要复用本码」。
  - 新增 `components/schemas` 12 个：请求体 `OrderCreateInput` / `PayIntentInput` / `ReviewCreateInput`；数据体 `OrderSummary` / `OrderDetail` / `PayIntentData` / `PayStatusData` / `ReviewItem` / `ReviewStats` / `OrderStatusLogItem` / `PaymentChannel` / `UserPublicProfile`（用户主页资料体；规格原名 `UserProfile` 与批次 1 个人完整资料 schema 重名，为不破坏既有 5 处引用改落此名，已上报主 agent 裁定）；`OrderStatus` / `PaymentStatus` 沿用 0.1.0 既有枚举（值域与规格完全一致，未重写）。
  - 新增 `tags`：`orders`（订单创建、支付、确认、取消与评价）。
  - 修订：错误码表 40xx 行由「批次 3 定义」具体化并同步分段说明（四段 → 五段）；`UserSummary.credit_score` 改为投产说明（b3 起随评价投产；无评价时为 null）；`GET /products/{id}` 可见性括注兑现（`trading` 仅买卖双方（以订单为准）与管理员、`sold` 仍不可见）；`GET /favorites/mine` 补条目可见性备案（`trading` 条目买卖双方可点入详情、`sold` 条目置灰不可点）；标签规划行标注批次 3 已建立交易域部分。
- 影响说明：
  - 双端共同：本版本即 b3 双端开发基线，契约冻结为 0.4.0（记入看板「契约冻结版本」列）；任一端发现契约缺陷 → 停手上报契约修订任务，不得私改。
  - 前端：重新生成 `src/api/types.ts`，新增 orders 契约同构 mock 模块 + users 主页 mock 扩展；`qrcode.react` 渲染固定文案二维码，pay-intent → pay-status 按 1 秒 × 最多 10 次轮询。
  - 后端：按新段实现交易域 10 接口（字段校验双端同源独立复验、下单并发双保险、pay-status 严格前置查询即推进单事务、评价同事务全量重算信誉分、用户主页同校可见性与防探测）；存量微改——`GET /products/{id}` trading 买方可见、收藏列表条目可见性、`GET /users/{id}` 路由在 `/users/me` 之后以 int converter 登记。

---

## [0.3.0] - 2026-10-21 · 批次 2 · both

- 操作人：b2api（契约增量任务 agent，worktree `.worktree/b2api`；规格：[02-商品域](../plan/02-商品域.md)「契约增量全案」节）
- 变更摘要：
  - 新增 `openapi.yaml` 商品域接口 14 个（`paths:`）：products 8——`GET /products`（本校在售分页列表，列表缓存 TTL 120s 为可选优化）、`POST /products`（发布，成功不依赖向量写入结果）、`GET /products/{id}`（详情，异步记录点击行为）、`PUT /products/{id}`（编辑，`image_ids` 全量替换）、`PATCH /products/{id}/status`（上下架流转）、`DELETE /products/{id}`（软删，图片与收藏记录保留）、`GET /products/mine`、`GET /products/search`（向量召回 top 60 + LIKE 降级 + `degraded` 字段，不写缓存）；favorites 3——`POST /products/{id}/favorite`、`DELETE /products/{id}/favorite`（取消幂等）、`GET /favorites/mine`（条目含 `favorited_at`，含 off_sale/sold/trading，deleted 不返回）；categories 1——`GET /categories`（仅启用、不分页、缓存 TTL 3600s）；uploads 1——`POST /uploads`（multipart，`purpose` 本批次仅 `product`，b4 聊天图扩展 `image_message`）；recommendations 1——`GET /recommendations/home`（画像 32 + 随机 8 补足、冷启动全随机 40、`refresh` 换一批）。
  - 新增业务错误码并写入 `info.description` 错误码表：30xx 段二码——3001 商品状态不允许该操作（409）/ 3002 商品已被管理员强制下架（403，仅管理员可恢复）；90xx 段补 9007 方法不支持（405 场景统一走 envelope）。
  - 新增 `components/schemas`：`ProductCondition`（成色 5 档枚举）/ `ProductDetail`（继承 ProductSummary 全字段）/ `ProductCreateInput`（发布/编辑共用，pattern/约束双端同源）/ `ProductStatusActionInput` / `FavoriteActionData`。
  - 新增 `tags`：`products` / `categories` / `favorites` / `recommendations` / `uploads`（`uploads` 为标签规划扩充的通用 tag，b4 聊天图复用）。
  - 修订：上传校验表述四件套 → 五件套（补内容魔数嗅探：PNG 8 字节签名 / JPEG SOI / WEBP RIFF+WEBP）；鉴权节补「图片 Cookie 通道」（login `Set-Cookie img_token` / `GET /images/{id}` 双通道 / logout 清除，仅图片路由接受 Cookie 认证）；`ProductSummary.condition` 由留白 string 定稿为 `ProductCondition` 枚举引用；错误码表 30xx 行由「批次 2 定义」具体化为二码；标签规划行标注批次 2 已建立商品域部分。
  - 修订补登（2026-10-23，P3 用户裁定「禁止收藏自家商品」，提交 `590359be`）：`POST /products/{id}/favorite` 描述与错误示例增补 409/9003「不能收藏自己发布的商品」语义及 `own_product` 示例——纯语义澄清、无 schema 结构变化，版本保持 0.3.0 不 bump；后端校验链、mock 同构与详情页 UI 已随 `fix/b2-fav-own` 五层落地。
- 影响说明：
  - 双端共同：本版本即 b2 双端开发基线，契约冻结为 0.3.0（记入看板「契约冻结版本」列）；任一端发现契约缺陷 → 停手上报契约修订任务，不得私改。
  - 前端：重新生成 `src/api/types.ts` 并同步契约同构 mock 5 个模块（商品发布/详情/列表搜索、收藏、分类选择器、图片上传、首页推荐）。
  - 后端：按冻结契约实现商品域 14 接口（字段校验双端同源独立复验、五件套上传、30xx 错误码、降级标记、Decimal 金额纪律）；b1 存量三处微改——auth 登录 `Set-Cookie img_token`、`GET /images/{id}` 双通道鉴权、405 全局错误统一 envelope（9007）。

---

## [0.2.0] - 2026-10-21 · 批次 1 · both

- 操作人：b1api（契约增量任务 agent，分支 `feat/api/b1-user-domain`；规格：[01-用户域](../plan/01-用户域.md)「契约增量全案」节）
- 变更摘要：
  - 新增 `openapi.yaml` 用户域接口 12 个（`paths:`）：auth 4——`POST /auth/register`、`POST /auth/login`、`POST /auth/logout`（Redis 故障时降级返回 `degraded` 结构）、`POST /auth/password/reset`（凭证不匹配与用户名不存在一律 `422 / 2004`，防探测）；users 4——`GET|PUT /users/me`、`PUT /users/me/password`、`POST /users/me/avatar`（multipart）；certification 2——`POST /certification/applications`（multipart）、`GET /certification/applications/mine`（不分页，个人历史申请量小）；schools 1——`GET /schools`（公开、仅启用、含校区、不分页）；images 1——`GET /images/{id}`（实体二进制不走 envelope；`student_card` 仅本人与管理员可读，越权/不存在一律 `404 / 9002`）。
  - 新增业务错误码 20xx 段六码并写入 `info.description` 错误码表：2001 用户名已存在（409）/ 2002 学号已被注册（409）/ 2003 原密码错误（400）/ 2004 重置凭证不匹配（422）/ 2005 用户名或密码错误（401）/ 2006 账号已被封禁（403）。
  - 新增 `components/schemas`：响应数据 `UserProfile` / `LoginData` / `AuthApplication` / `SchoolWithCampuses`；请求体 `RegisterInput` / `LoginInput` / `PasswordResetInput` / `ProfileUpdateInput` / `PasswordChangeInput`（`username` / `password` / `phone` 等校验 pattern 双端同源落入 schema）。
  - 新增 `tags`：`auth` / `users` / `certification` / `schools` / `images`。
  - 修订文档级遗留：规范引用 v0.4 → v0.5；错误码表 20xx 行由「批次 1 定义」具体化为六码并补「20xx 段为本版本新增」说明；标签规划行标注批次 1 已建立用户域部分（`images` 商品图用途批次 2 扩展）；`bearerAuth` 描述改为「由 `POST /api/auth/login` 签发」；`ImageRef` 描述改为「见 `GET /api/images/{id}`」；`UserSummary.credit_score` 描述补「批次 3 起有评价后非空」。
- 影响说明：
  - 双端共同：本版本即 b1 双端开发基线，契约冻结为 0.2.0（记入看板「契约冻结版本」列）；任一端发现契约缺陷 → 停手上报契约修订任务（`feat/api/b1-<主题>`，代号 `b1api2`），不得私改。
  - 前端：重新生成 `src/api/types.ts` 并同步契约同构 mock（登录 / 注册 / 找回密码 / 认证提交与状态 / 个人中心）。
  - 后端：按冻结契约实现用户域 12 接口（bcrypt 存储纪律、上传四件套、jti 黑名单与登录限流、学生证照片访问控制）。

---

## [0.1.0] - 2026-10-20 · 批次 0 · both

- 操作人：主 agent（契约基线建立会话，经用户确认范围：仅批次 0；错误码采用分段业务码方案）
- 变更摘要：
  - 新增 `openapi.yaml`：OpenAPI 3.0.3 基线。统一响应体 `{ code, message, data }`；分段业务错误码（10xx 认证权限、90xx 系统通用已定义，20xx–60xx 段位预留）；分页参数（`page`/`page_size`，默认 20 上限 100）与 `PaginatedData` 容器；公共 schema（`UserSummary`、`ProductSummary`、`ImageRef`、`CategoryRef`、`SchoolRef`、`CampusRef`、`SuccessEnvelope`、`ErrorEnvelope`）与 8 个业务枚举（角色/认证/账号/商品/复核/订单/支付/消息类型，值域照需求分析状态机）；可复用错误响应（401/403/404/422/409/429/500）；批次 0 骨架接口 `GET /health`、`GET /openapi.json`、`GET /docs`。
  - 新增 `websocket-事件.md`：Socket.IO 连接与鉴权规范（握手 `auth: { token }`、`connect_error` 复用 REST 错误码、重连与在线状态语义）、事件命名规范、事件总表（8 事件基线；`typing` 标记 P2 不实现仅预留命名）、批次 4 定稿清单。
  - 新增 `CHANGELOG.md`：本文件，含条目格式约定。
- 影响说明：
  - 前端（批次 0）：以 `openapi.yaml` 建立 `openapi-typescript` 类型生成脚本与 `src/api/` 客户端骨架、mock 机制；`/api/health` 为首个可对接接口。
  - 后端（批次 0）：以 `GET /health`（四库连通 + Embedding 模式）、`GET /openapi.json`、`GET /docs`（flask-swagger-ui）为骨架交付项；`src/common/` 统一响应封装与错误码表按本契约实现。
  - 双端共同：后续批次接口须按总则（错误码、分页、时间/金额格式、403/404 隔离语义、降级标记）追加，不得偏离。
