import { existsSync } from 'fs';
import { join } from 'path';
import PptxGenJS from 'pptxgenjs';

const root = import.meta.dir;
const screenshotDir = join(root, 'screenshots');
const output = join(root, '致雅传媒矩阵管理平台-网页操作教程.pptx');

const pptx = new PptxGenJS();
pptx.layout = 'LAYOUT_WIDE';
pptx.author = '致雅传媒';
pptx.company = '致雅传媒';
pptx.subject = '矩阵管理平台网页操作教程';
pptx.title = '致雅传媒矩阵管理平台 - 网页操作教程';
pptx.lang = 'zh-CN';
pptx.theme = {
  headFontFace: 'Microsoft YaHei',
  bodyFontFace: 'Microsoft YaHei',
  lang: 'zh-CN',
};
pptx.defineLayout({ name: 'WIDE', width: 13.333, height: 7.5 });

const C = {
  navy: '071827',
  navy2: '0C2235',
  blue: '2E8BFF',
  cyan: '40D3E8',
  white: 'F7FBFF',
  muted: 'A8BACB',
  green: '2ED19A',
  amber: 'F5B940',
  border: '24425A',
};

function addBase(slide: PptxGenJS.Slide, title: string, section: string) {
  slide.background = { color: C.navy };
  slide.addShape(pptx.ShapeType.rect, { x: 0, y: 0, w: 13.333, h: 0.16, fill: { color: C.blue }, line: { color: C.blue } });
  slide.addText(section, { x: 0.45, y: 0.34, w: 2.3, h: 0.28, fontFace: 'Microsoft YaHei', fontSize: 8.5, color: C.cyan, bold: true, charSpacing: 0.5, margin: 0 });
  slide.addText(title, { x: 0.45, y: 0.63, w: 8.4, h: 0.55, fontFace: 'Microsoft YaHei', fontSize: 23, color: C.white, bold: true, margin: 0 });
}

function addScreenshot(slide: PptxGenJS.Slide, file: string) {
  const path = join(screenshotDir, file);
  if (!existsSync(path)) throw new Error(`Missing screenshot: ${path}`);
  slide.addShape(pptx.ShapeType.roundRect, { x: 0.38, y: 1.35, w: 8.35, h: 4.697, rectRadius: 0.08, fill: { color: '0A1E31' }, line: { color: C.border, width: 1.2 }, shadow: { type: 'outer', color: '000000', opacity: 0.25, blur: 2, angle: 45, distance: 1 } });
  slide.addImage({ path, x: 0.4, y: 1.37, w: 8.31, h: 4.65 });
  slide.addText('真实项目网页截图', { x: 0.45, y: 6.2, w: 2.1, h: 0.22, fontFace: 'Microsoft YaHei', fontSize: 7.5, color: '7691A5', margin: 0 });
}

function addGuide(slide: PptxGenJS.Slide, use: string, steps: string[], note: string) {
  slide.addShape(pptx.ShapeType.roundRect, { x: 9.02, y: 1.35, w: 3.88, h: 5.62, rectRadius: 0.08, fill: { color: C.navy2 }, line: { color: C.border, width: 1.1 } });
  slide.addText('怎么用', { x: 9.35, y: 1.63, w: 1.2, h: 0.27, fontFace: 'Microsoft YaHei', fontSize: 12, color: C.cyan, bold: true, margin: 0 });
  slide.addText(use, { x: 9.35, y: 1.98, w: 3.1, h: 0.58, fontFace: 'Microsoft YaHei', fontSize: 10, color: C.white, margin: 0, breakLine: false, valign: 'mid' });
  let y = 2.75;
  steps.forEach((step, i) => {
    slide.addShape(pptx.ShapeType.ellipse, { x: 9.34, y: y + 0.02, w: 0.28, h: 0.28, fill: { color: C.blue }, line: { color: C.blue } });
    slide.addText(String(i + 1), { x: 9.34, y: y + 0.075, w: 0.28, h: 0.12, fontFace: 'Arial', fontSize: 7, color: 'FFFFFF', bold: true, align: 'center', margin: 0 });
    slide.addText(step, { x: 9.75, y, w: 2.75, h: 0.52, fontFace: 'Microsoft YaHei', fontSize: 10, color: C.white, margin: 0, breakLine: false, fit: 'shrink' });
    y += 0.82;
  });
  slide.addShape(pptx.ShapeType.roundRect, { x: 9.32, y: 5.55, w: 3.2, h: 1.02, rectRadius: 0.06, fill: { color: '162F45' }, line: { color: C.border, width: 0.7 } });
  slide.addText('注意', { x: 9.55, y: 5.75, w: 0.6, h: 0.18, fontFace: 'Microsoft YaHei', fontSize: 8, color: C.amber, bold: true, margin: 0 });
  slide.addText(note, { x: 9.55, y: 5.99, w: 2.7, h: 0.4, fontFace: 'Microsoft YaHei', fontSize: 8.5, color: C.muted, margin: 0, fit: 'shrink' });
}

function addPage(title: string, section: string, file: string, use: string, steps: string[], note: string) {
  const slide = pptx.addSlide();
  addBase(slide, title, section);
  addScreenshot(slide, file);
  addGuide(slide, use, steps, note);
  slide.addNotes(`真实项目页面：${title}\n使用场景：${use}\n步骤：${steps.join('；')}\n注意：${note}`);
}

// Cover
{
  const slide = pptx.addSlide();
  slide.background = { color: C.navy };
  slide.addImage({ path: join(screenshotDir, '01-dashboard.png'), x: 0, y: 0, w: 13.333, h: 7.5, transparency: 33 });
  slide.addShape(pptx.ShapeType.rect, { x: 0, y: 0, w: 13.333, h: 7.5, fill: { color: C.navy, transparency: 28 }, line: { color: C.navy, transparency: 100 } });
  slide.addShape(pptx.ShapeType.roundRect, { x: 0.65, y: 1.12, w: 5.68, h: 4.9, rectRadius: 0.1, fill: { color: '071827', transparency: 10 }, line: { color: C.border, width: 1 } });
  slide.addText('致雅传媒\n矩阵管理平台', { x: 1.05, y: 1.72, w: 4.85, h: 1.45, fontFace: 'Microsoft YaHei', fontSize: 28, bold: true, color: C.white, margin: 0, breakLine: false });
  slide.addText('网页版操作教程', { x: 1.05, y: 3.45, w: 3.2, h: 0.42, fontFace: 'Microsoft YaHei', fontSize: 16, color: C.cyan, bold: true, margin: 0 });
  slide.addText('以真实管理台页面为例，带你完成账号、素材、发布、任务与数据的日常操作。', { x: 1.05, y: 4.1, w: 4.65, h: 0.7, fontFace: 'Microsoft YaHei', fontSize: 12, color: 'D7E6F3', margin: 0, fit: 'shrink' });
  slide.addText('面向：运营同事 · 版本：网页版', { x: 1.05, y: 5.35, w: 4.5, h: 0.25, fontFace: 'Microsoft YaHei', fontSize: 9, color: C.muted, margin: 0 });
  slide.addNotes('本教程所有界面均来自当前项目实际运行的网页版管理台。');
}

addPage('从仪表盘开始：先掌握今日全局', '01 / 每日总览', '01-dashboard.png', '每天登录后，先确认矩阵是否正常运转。', [
  '查看顶部数据模式与消息提醒。',
  '浏览账号数、粉丝、播放、点赞、评论等核心指标。',
  '通过发布日历和任务状态定位当天需要跟进的事项。',
], '“暂无数据”不等于 0，通常表示尚未采集到对应指标。');

addPage('账号管理：维护账号、登录状态与数据同步', '02 / 账号管理', '02-accounts.png', '需要新增账号、补采数据或处理登录失效时使用。', [
  '使用搜索和筛选快速定位账号。',
  '点击“补采”刷新账号的最新数据。',
  '登录失效时，先确保已绑定在线执行端，再发起登录。',
], '停用账号优先选择“归档”；彻底删除会移除相关历史数据。');

addPage('消息中心：集中处理私信、评论与回复', '03 / 互动跟进', '03-interactions.png', '运营同事每天从这里查看待处理互动。', [
  '按平台、账号和消息类型筛选。',
  '勾选“只看未读”集中处理新消息。',
  '点击“平台查看”回到对应创作者后台完成回复。',
], '系统负责汇总与提醒；实际平台内回复仍需按平台规则执行。');

addPage('素材管理：先入库，再发起矩阵发布', '04 / 素材库', '04-assets.png', '统一管理视频、封面和基础文案。', [
  '点击“上传素材”录入视频、封面、名称和统一文案。',
  '在素材卡片中核对文件和说明。',
  '点击“创建发布”，把当前素材带入矩阵发布页面。',
], '已被发布任务引用的素材不能删除，避免影响历史任务。');

addPage('矩阵发布：一次配置，分发到多个账号', '05 / 创建发布任务', '05-publish.png', '这是创建新发布任务的主入口。', [
  '填写任务名称、选择视频素材，必要时设定预约时间。',
  '选择目标账号或矩阵分组。',
  '按平台覆盖标题与文案，完成右侧预检后创建任务。',
], '系统只自动填写内容；最终发布按钮始终由运营人员确认。');

addPage('任务管理：追踪每个平台子任务的执行进度', '06 / 发布跟踪', '06-tasks.png', '创建任务后，从这里查看它是否进入人工确认或异常状态。', [
  '用任务名称和状态筛选定位目标任务。',
  '展开任务查看不同平台的子任务进度。',
  '失败任务可重试；待确认任务在确认发布后登记作品链接。',
], '删除任务不可恢复；仅在确认不再需要保留发布记录时删除。');

addPage('数据中心：从矩阵趋势复盘到单条作品', '07 / 数据复盘', '07-data.png', '复盘内容表现、比较平台与导出数据时使用。', [
  '先看近 30 日趋势和平台播放占比。',
  '在已发布视频表按标题、账号和平台筛选。',
  '需要离线分析时，点击右上角“导出 Excel”。',
], '不同平台指标口径分别保留；跨平台比较时应关注口径差异。');

addPage('执行终端：查看运营电脑与命令队列', '08 / 终端协同', '08-executors.png', '当账号登录、采集或发布准备异常时，到这里排查。', [
  '先确认绑定运营电脑是否在线。',
  '查看命令状态、失败原因或“等待人工”提示。',
  '对失败或取消的命令执行重试；必要时取消等待中的命令。',
], '平台登录态保存在运营电脑的独立浏览器环境，不上传到管理服务器。');

addPage('系统设置：配置采集计划、权限与审计', '09 / 系统设置', '09-settings.png', '超级管理员在这里维护运行规则和团队访问范围。', [
  '设置自动采集开关、时区和每日执行时间。',
  '查看各角色的权限边界和团队成员。',
  '在审计日志中追溯登录、素材、发布与终端操作。',
], '修改采集计划后立即生效；只向具备权限的成员开放管理功能。');

// Closing workflow
{
  const slide = pptx.addSlide();
  addBase(slide, '日常工作路线：按这个顺序完成一次矩阵运营', '10 / 一次完整操作');
  const cards = [
    ['素材入库', '04-assets.png', '上传视频和统一文案'],
    ['创建发布', '05-publish.png', '选择账号、平台内容和计划'],
    ['任务跟进', '06-tasks.png', '处理待确认、失败和重试'],
    ['数据复盘', '07-data.png', '查看表现并导出数据'],
  ];
  cards.forEach((item, i) => {
    const x = 0.48 + i * 3.18;
    slide.addShape(pptx.ShapeType.roundRect, { x, y: 1.42, w: 2.76, h: 4.78, rectRadius: 0.06, fill: { color: C.navy2 }, line: { color: C.border, width: 1 } });
    slide.addImage({ path: join(screenshotDir, item[1]), x: x + 0.12, y: 1.55, w: 2.52, h: 1.42 });
    slide.addShape(pptx.ShapeType.ellipse, { x: x + 0.15, y: 3.22, w: 0.38, h: 0.38, fill: { color: C.blue }, line: { color: C.blue } });
    slide.addText(String(i + 1), { x: x + 0.15, y: 3.31, w: 0.38, h: 0.1, fontFace: 'Arial', fontSize: 7, color: 'FFFFFF', bold: true, align: 'center', margin: 0 });
    slide.addText(item[0], { x: x + 0.62, y: 3.2, w: 1.85, h: 0.28, fontFace: 'Microsoft YaHei', fontSize: 13, bold: true, color: C.white, margin: 0 });
    slide.addText(item[2], { x: x + 0.22, y: 3.82, w: 2.3, h: 0.6, fontFace: 'Microsoft YaHei', fontSize: 10, color: C.muted, margin: 0, fit: 'shrink' });
    if (i < cards.length - 1) slide.addText('→', { x: x + 2.79, y: 3.55, w: 0.25, h: 0.25, fontFace: 'Arial', fontSize: 19, color: C.cyan, bold: true, margin: 0, align: 'center' });
  });
  slide.addShape(pptx.ShapeType.roundRect, { x: 0.48, y: 6.48, w: 12.25, h: 0.48, rectRadius: 0.05, fill: { color: '12334C' }, line: { color: C.border, width: 0.8 } });
  slide.addText('核心原则：账号登录态留在运营电脑；验证码、登录失效和页面变化会暂停任务；最终发布由运营人员确认。', { x: 0.76, y: 6.61, w: 11.65, h: 0.18, fontFace: 'Microsoft YaHei', fontSize: 10, color: 'D7E6F3', margin: 0, align: 'center' });
  slide.addNotes('完整工作流：素材入库 → 创建发布 → 任务跟进 → 数据复盘。');
}

await pptx.writeFile({ fileName: output });
console.log(`Created ${output}`);
