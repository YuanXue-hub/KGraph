// 验证真实本地算法与图谱；在线候选仅在显式隔离的测试向量服务中验证。
import {chromium,expect} from '@playwright/test';
import fs from 'node:fs/promises';
const dir='../artifacts/retrieval-path';
await fs.mkdir(dir,{recursive:true});
const base=process.env.RETRIEVAL_TEST_URL||'http://127.0.0.1:5187';
const fixture=process.env.RETRIEVAL_FIXTURE==='1';
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}:{})});
const page=await browser.newPage({viewport:{width:1536,height:1120}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const result={errors,fixture_vectors:fixture};
const nodes=state=>page.locator(`.business-node[data-retrieval-state="${state}"]`);
const edges=state=>page.locator('.business-graph .trace-edge-'+state);
const cards=()=>page.locator('.business-node');
const shot=async name=>page.screenshot({path:dir+'/fix-'+name+'.png',fullPage:true,animations:'disabled'});
async function choose(label,option){await page.getByRole('combobox',{name:label,exact:true}).click();await page.getByRole('option',{name:option,exact:true}).click();}
async function finish(stage){
 await expect(page.getByRole('button',{name:'运行检索',exact:true})).toBeEnabled();
 const pause=page.getByRole('button',{name:'暂停',exact:true});
 if(await pause.isVisible())await pause.click();
 await page.locator(`[data-stage="${stage}"]`).click();
}
try{
 await page.goto(base);
 await expect(page.locator('[data-stage="project"]')).toHaveAttribute('data-state','done');
 await expect(edges('result')).toHaveCount(6);await expect(nodes('result')).toHaveCount(7);
 await expect(cards()).toHaveCount(10);await expect(nodes('excluded')).toHaveCount(3);
 result.structured={matched_nodes:10,result_nodes:7,excluded_nodes:3};
 await shot('01-structured-result');
 await page.locator('[data-stage="bind"]').click();await expect(cards()).toHaveCount(1);
 await page.locator('[data-stage="match"]').click();await expect(edges('current')).toHaveCount(9);
 await page.locator('[data-stage="filter"]').click();await expect(edges('current')).toHaveCount(6);await expect(nodes('excluded')).toHaveCount(3);
 await page.getByRole('button',{name:'关系遍历 BFS · 关联路径'}).click();
 await expect(cards()).toHaveCount(0);await choose('扩展层数','1 层');
 await page.getByRole('button',{name:'运行检索',exact:true}).click();await finish('paths');
 await expect(cards()).toHaveCount(7);await expect(page.locator('.business-node.kind-LogisticsEvent')).toHaveCount(0);
 await expect(nodes('dim')).toHaveCount(0);result.bfs_one_hop={nodes:7,unvisited_nodes:0};
 await shot('02-bfs-one-hop');
 await choose('扩展层数','4 层');
 await page.getByRole('button',{name:'运行检索',exact:true}).click();await finish('paths');
 await expect(cards()).toHaveCount(19);await expect(edges('result')).toHaveCount(21);
 await page.locator('.business-node.kind-LogisticsEvent').filter({hasText:'已签收'}).click();
 await expect(page.locator('.trace-graph-note')).toContainText('发现路径');await expect(edges('current')).toHaveCount(3);await expect(nodes('current')).toHaveCount(4);
 result.bfs_path={nodes:4,edges:3};
 await page.getByRole('button',{name:'语义检索 + 图扩展 Embedding · 相似候选'}).click();
 await expect(cards()).toHaveCount(0);await expect(page.getByRole('combobox',{name:'关系范围',exact:true})).toHaveText('配送关系');
 await page.getByLabel('语义检索线索').fill('查询订单 20260919001042 的配送记录');
 await page.getByRole('button',{name:'运行检索',exact:true}).click();await finish('organize');
 await expect(cards()).toHaveCount(11);await expect(page.locator('.route-stage')).toHaveCount(3);
 await expect(page.locator('.entity-hero')).toContainText('20260919001042');
 await expect(page.locator('.business-node.kind-Product')).toHaveCount(0);
 await expect(page.locator('.route-caption')).toContainText('已跳过向量召回');
 result.exact={order:'20260919001042',delivery_nodes:11,stages:await page.locator('.route-stages').innerText()};
 await shot('03-exact-delivery');
 await page.getByRole('button',{name:'查看全量图谱'}).click();
 await expect(page.locator('.graph-panel .panel-heading')).toContainText('1983 个实体');
 await page.getByRole('button',{name:'返回检索子图'}).click();await expect(cards()).toHaveCount(11);
 await choose('关系范围','全部业务关系');
 await page.getByRole('button',{name:'运行检索',exact:true}).click();await finish('organize');await expect(cards()).toHaveCount(19);
 await page.getByLabel('语义检索线索').fill('查询订单 99999999999999 的配送记录');
 await page.getByRole('button',{name:'运行检索',exact:true}).click();
 await expect(page.getByRole('alert')).toContainText('没有该订单');await expect(cards()).toHaveCount(0);
 if(fixture){
  await page.evaluate(()=>{const label=document.createElement('div');label.id='fixture-label';label.textContent='测试向量 · 仅验证候选选择与图扩展，不代表在线模型效果';label.style.cssText='position:fixed;bottom:0;left:0;right:0;z-index:9999;background:#fff0bb;color:#664300;padding:8px;text-align:center;font:12px sans-serif';document.body.append(label);});
  await choose('关系范围','配送关系');await page.getByLabel('语义检索线索').fill('测试：咖啡机配送线索');
  await page.getByRole('button',{name:'运行检索',exact:true}).click();
  await expect(page.locator('.route-status')).toHaveText('待选择候选');await expect(cards()).toHaveCount(5);
  await expect(page.locator('.react-flow__edge')).toHaveCount(0);await expect(page.locator('.candidate-options button')).toHaveCount(5);
  await expect(page.locator('[data-stage="expand"]')).toHaveAttribute('data-state','idle');
  await shot('04-semantic-candidates-fixture');
  await page.locator('.candidate-options button').filter({hasText:'20260912030090'}).click();await finish('organize');
  await expect(page.locator('.entity-hero')).toContainText('20260912030090');
  await expect(page.locator('.business-node.kind-Order')).toHaveCount(1);
  await expect(page.locator('.business-node.kind-Order')).toContainText('20260912030090');
  result.semantic_fixture={selected_order:'20260912030090',nodes:await cards().count(),caption:await page.locator('.route-caption').innerText()};
  await shot('05-semantic-selected-fixture');
  await page.getByRole('button',{name:'运行检索',exact:true}).click();await expect(page.locator('.route-status')).toHaveText('待选择候选');
  await page.getByRole('button',{name:'取消并修改线索'}).click();await expect(page.getByLabel('语义检索线索')).toBeEnabled();await expect(cards()).toHaveCount(0);
  await page.getByRole('button',{name:'运行检索',exact:true}).click();await expect(page.locator('.route-status')).toHaveText('待选择候选');
  await page.setViewportSize({width:1280,height:900});
  result.narrow_overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
  expect(result.narrow_overflow).toBe(false);await shot('06-narrow-candidates-fixture');
  await page.getByRole('button',{name:'取消并修改线索'}).click();
 }
 expect(errors).toEqual([]);
 await fs.writeFile(dir+'/fix-browser-check.json',JSON.stringify(result,null,2));
 console.log(JSON.stringify(result,null,2));
}finally{await browser.close();}
