#!/usr/bin/env python3
"""Engineering fixtures for Workbench and native export, not AI or release acceptance."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from svg_to_pptx.pptx_package.builder import create_pptx_with_native_svg
from workbench import server


INK = '#163B40'
JADE = '#197668'
PAPER = '#F8F5EC'
FONT = 'Microsoft YaHei, sans-serif'


def text(x, y, value, size=28, color=INK):
    return (f'<text x="{x}" y="{y}" font-size="{size}" '
            f'fill="{color}">{escape(value)}</text>')


def rect(x, y, width, height, color):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{color}"/>'


def lines(*values):
    return ''.join(text(72, 228 + 86 * i, value) for i, value in enumerate(values))


def picture(name, x, y, width, height):
    return (f'<image x="{x}" y="{y}" width="{width}" height="{height}" '
            f'href="../images/{name}.png"/>')


def landscape(folder, name, dusk=False):
    """Draw two registered ridgelines and their reflection in the lake."""
    sky, sun = ('#EBAD84', '#FFF2CA') if dusk else ('#B1DCDB', '#FFE0A0')
    image = Image.new('RGB', (720, 400), sky)
    draw = ImageDraw.Draw(image)
    draw.ellipse((500, 38, 595, 133), fill=sun)
    draw.polygon([(0, 235), (160, 85), (310, 220), (460, 125), (720, 245),
                  (720, 350), (0, 350)], fill='#588782')
    draw.polygon([(0, 275), (220, 178), (355, 254), (560, 163), (720, 260),
                  (720, 315), (0, 315)], fill=INK)
    draw.rectangle((0, 300, 720, 400), fill='#81BCB4')
    for i in range(5):
        draw.line((470 - 8*i, 320 + 13*i, 594 + 8*i, 320 + 13*i), fill=sun, width=3)
    image.save(folder / f'{name}.png')


def shapes_in(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from shapes_in(shape.shapes)
        else:
            yield shape


class ChineseExportFixtures(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.client = server.create_app(temp.name, idle_timeout=0).test_client()
        self.headers = {}
        reply = self.rpc('initialize', {'protocolVersion': '2025-03-26'})
        self.assertEqual(reply.json['result']['protocolVersion'], '2025-03-26')
        self.headers['Mcp-Session-Id'] = reply.headers['Mcp-Session-Id']
        ack = self.client.post('/mcp', headers=self.headers, json={
            'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.assertEqual(ack.status_code, 202)

    def rpc(self, method, params):
        reply = self.client.post('/mcp', headers=self.headers, json={
            'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
        self.assertEqual(reply.status_code, 200, reply.data)
        self.assertNotIn('error', reply.json)
        return reply

    def tool(self, name, **args):
        result = self.rpc('tools/call', {'name': name, 'arguments': args}).json['result']
        self.assertFalse(result.get('isError'), result)
        return json.loads(result['content'][0]['text'])

    def cli(self, script, *args):
        run = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                             capture_output=True, encoding='utf-8', timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def export_fixture(self, pages, *, canvas='ppt169', sources=None, pictures=()):
        width, height = (1024, 768) if canvas == 'ppt43' else (1280, 720)
        examples = self.tool('list_examples')['examples']
        example = next(e for e in examples if e['canvas'] == canvas)
        tid = self.tool('create_task', example_id=example['id'], topic=pages[0][0],
                        submit=sources is None)['task_id']
        api = f'/api/tasks/{tid}'
        if sources:
            materials = {name: value.encode('utf-8') for name, value in sources.items()}
            upload = self.client.post(api + '/uploads', data={
                'files': [(io.BytesIO(data), name) for name, data in materials.items()]})
            self.assertEqual(upload.status_code, 201, upload.data)
            expected = [{'name': name, 'size': len(data)} for name, data in materials.items()]
            self.assertCountEqual(upload.json['uploads'], expected)
            self.assertEqual(self.client.post(api + '/submit').json['status'], 'submitted')
            uploads = self.tool('get_task', task_id=tid)['uploads_present']
            self.assertCountEqual(uploads, expected)
        project = Path(self.tool('claim_task', task_id=tid)['project_dir'])
        if sources:
            staged = project.parent / '.workbench' / 'tasks' / tid / 'uploads'
            paths = [staged / item['name'] for item in uploads]
            self.cli('project_manager.py', 'import-sources', project, *paths, '--copy')
            imported = {name: (project / 'sources' / name).read_bytes() for name in materials}
            self.assertEqual(imported, materials)
            content = b'\n'.join(imported.values()).decode('utf-8')
            for _, recommendation, body in pages[1:-1]:
                self.assertIn(recommendation, content)
                self.assertIn(ET.fromstring(f'<g>{body}</g>')[-1].text, content)
        outline = '# ' + pages[0][0] + '\n\n' + '\n\n'.join(
            f'## {title}\n- {takeaway}' for title, takeaway, _ in pages)
        self.tool('submit_outline', task_id=tid, markdown=outline)
        self.assertEqual(self.client.post(api + '/outline/confirm', json={}).status_code, 200)
        confirmed = self.tool('get_outline_status', task_id=tid)
        self.assertEqual(confirmed['status'], 'confirmed')
        self.assertEqual(confirmed['markdown'].strip(), outline)
        lock = (f"<!-- ppt-master-schema: spec-lock/v1 -->\n# Execution Lock\n\n"
                f"## canvas\n- viewBox: 0 0 {width} {height}\n- format: {canvas}\n"
                f"## colors\n- bg: {PAPER}\n- text: {INK}\n- primary: {JADE}\n- accent: #DCEBE4\n"
                f"## typography\n- font_family: {FONT}\n- title_family: {FONT}\n"
                f"- body_family: {FONT}\n- title: 44\n- body: 28\n- caption: 24\n"
                "## pptx_structure\n- mode: flat\n")
        (project / 'spec_lock.md').write_text(lock, encoding='utf-8')
        for i, (_, name) in enumerate(pictures):
            landscape(project / 'images', name, dusk=bool(i % 2))
        for i, (title, takeaway, body) in enumerate(pages, 1):
            role = 'cover' if i == 1 else 'ending' if i == len(pages) else 'content'
            svg = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
                f'font-family="{FONT}" data-pptx-page-role="{role}">'
                + rect(0, 0, width, height, PAPER)
                + f'<g id="heading" data-pptx-bounds="72 40 {width - 144} 100">'
                + rect(72, 46, 68, 8, JADE) + text(72, 124, title, 44) + '</g>'
                + f'<g id="content" data-pptx-bounds="72 152 {width - 144} {height - 242}">'
                + body + '</g>'
                + f'<g id="takeaway" data-pptx-bounds="72 {height - 88} {width - 144} 44">'
                + text(72, height - 62, takeaway, 24) + '</g></svg>'
            )
            (project / 'svg_output' / f'{i:02}.svg').write_text(svg, encoding='utf-8')
        self.tool('report_progress', task_id=tid, stage='export', done=len(pages), total=len(pages))
        self.cli('svg_quality_checker.py', project, '--canonical-authoring', '--stage', 'final', '--json')
        report = json.loads((project / 'validation/svg_quality_report.json').read_text('utf-8'))
        self.assertEqual(report['summary']['errors'], 0, report)
        # Exercise only the compiler; these fixtures have no visual review and cannot be delivered.
        path = project / 'exports' / 'engineering-fixture.pptx'
        self.assertTrue(create_pptx_with_native_svg(
            sorted((project / 'svg_output').glob('*.svg')), path, resource_root=project,
            canvas_format=canvas, pptx_structure='flat', use_compat_mode=False,
            workers=1, verbose=False, primary_language='zh-CN'))
        deck = Presentation(path)
        self.assertEqual(len(deck.slides), len(pages))
        self.assertAlmostEqual(deck.slide_width / deck.slide_height, width / height, places=3)
        for i, (slide, (title, takeaway, body)) in enumerate(zip(deck.slides, pages)):
            shapes = list(shapes_in(slide.shapes))
            editable = [s.text for s in shapes if s.has_text_frame]
            self.assertIn(title, editable)
            self.assertIn(takeaway, editable)
            for label in ET.fromstring(f'<g>{body}</g>').iter('text'):
                self.assertIn(label.text, editable)
            for index, name in pictures:
                if index == i:
                    blobs = [s.image.blob for s in shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
                    self.assertIn((project / 'images' / f'{name}.png').read_bytes(), blobs)
        params = {'name': 'finish_task', 'arguments': {'task_id': tid}}
        blocked = self.rpc('tools/call', params).json['result']
        self.assertTrue(blocked.get('isError'), blocked)
        self.assertIn('视觉复核', blocked['content'][0]['text'])

    def test_quarterly_report(self):
        bars = ''
        for i, (month, revenue) in enumerate([('四月', 320), ('五月', 400), ('六月', 480)]):
            y = 216 + i * 99
            bars += text(72, y + 29, month) + rect(180, y, revenue * 1.6, 36, JADE)
            bars += text(205 + revenue * 1.6, y + 29, str(revenue))
        self.export_fixture([
            ('二季度经营复盘', '续约贡献主要增量，下季度优先保障交付。', text(72, 345, '1,200 万元', 84)
             + text(78, 424, '季度收入　｜　环比增长 20%')),
            ('月度收入持续上行', '六月收入较四月增加 160 万元。', text(72, 183, '收入（万元）', 22) + bars),
            ('三季度执行重点', '七月底复核续约率与交付周期。', lines('销售组｜提前四周启动重点客户续约',
             '交付组｜为新增项目预留两组实施人员', '运营组｜每周跟踪合同到账进度'))])

    def test_product_proposal(self):
        table = ''
        for i, row in enumerate([('方案', '上线周期', '现场影响'), ('全店切换', '六周', '全员同步培训'),
                                 ('分店试点', '两周', '单店轮班培训')]):
            y = 196 + i * 94
            table += rect(72, y, 1100, 72, JADE if i == 0 else '#DCEBE4')
            for x, value in zip((94, 442, 782), row):
                table += text(x, y + 46, value, color=PAPER if i == 0 else INK)
        self.export_fixture([
            ('门店补货试点提案', '申请两周试点，先验证缺货提醒能否缩短响应时间。', lines('试点范围｜城南店生鲜组')),
            ('两种上线方案', '选择分店试点，控制首轮培训成本。', table),
            ('补货处理流程', '店长每日核对未关闭的提醒。', lines('① 货架员扫码登记缺货', '↓ 系统按配送批次汇总',
                                                      '↓ 仓管确认后回传到店时间')),
            ('从试点到推广', '连续七天按时补货率达到九成后扩店。', lines('第一周｜配置商品清单并培训',
                                                      '第二周｜记录提醒到签收的时长', '第三周｜评审结果并确定扩店名单'))])

    def test_long_doc_digest(self):
        findings = [
            ('开放时间', '晚间到访集中', '将闭馆时间延至二十点', '六成受访上班族只能在下班后到访，现行闭馆前半小时仍有读者排队。'),
            ('入口导览', '首次到访容易迷路', '在南门增设楼层图', '访谈员从公交站跟随新读者入馆，发现南门没有通往阅览区的明确指引。'),
            ('馆藏结构', '儿童科普供给偏少', '优先补充自然科学读物', '周末登记簿反复出现昆虫与天文主题需求，同类馆藏多数已被借走。'),
            ('座位供给', '长桌插座不足', '调整带电座位标识', '工作日下午有空座，但携带电脑的读者仍在柜台询问可用电源的位置。'),
            ('活动组织', '亲子场次常有空位', '开放候补递补通道', '报名系统显示满员，签到记录却持续出现临时缺席，现场家庭无法补位。'),
            ('借阅手续', '自助归还缺少反馈', '增加归还成功提示', '多位读者在投入书籍后重新排队，向值班人员确认自己的借阅记录已更新。'),
            ('志愿排班', '午间咨询无人接替', '设置半小时交接班', '值班日志显示，咨询较集中的午餐时段与两组志愿者的休息时间重叠。'),
            ('成效追踪', '尚缺统一观察口径', '每周记录等待时长', '各点位使用不同方式描述排队情况，难以判断扩容措施是否真正改善服务。')]
        sources = {
            '社区书房走访记录.md': '# 社区书房走访记录\n\n' + '\n\n'.join(
                f'## {area}\n{detail}' for area, _, _, detail in findings),
            '工作组建议.md': '# 工作组建议\n\n' + '\n'.join(
                f'- {area}：{action}。' for area, _, action, _ in findings),
        }
        pages = [('社区书房调研摘要', '四周试行，从到馆体验追踪到服务反馈。', lines('观察范围｜入口、阅览区与借还柜台'))]
        for area, finding, action, detail in findings:
            pages.append((area + '｜' + finding, action + '。', text(72, 248, '走访观察', 24, JADE)
                          + text(72, 342, detail, 24)))
        pages.append(('试行与复盘', '第四周由馆长主持服务复盘。', lines('先调整开放时段和入口标识',
                                                        '再核对图书周转、候补签到与排队记录')))
        self.export_fixture(pages, sources=sources)

    def test_teaching_courseware(self):
        self.export_fixture([
            ('湖畔写生课', '学习目标：用三种色阶区分空间层次。', lines('《风景观察》课堂练习')),
            ('观察远近层次', '【观察】远山与近岸，哪一处颜色更深？',
             picture('lake', 72, 206, 540, 300) + text(660, 288, '远山偏浅。') + text(660, 383, '近岸偏深。')),
            ('比较晨昏色彩', '请用「冷」和『暖』描述两幅画。', picture('sunset', 72, 206, 540, 300)
             + text(660, 300, '夕照染暖天空。')),
            ('画出自己的湖岸', '互评时指出一处最清楚的明暗对比。', lines('先画天空，再叠远山。', '最后用深色勾出近岸。'))],
            canvas='ppt43', pictures=[(1, 'lake'), (2, 'sunset')])

    def test_brand_visual_story(self):
        def hero(name, badge, headline, detail):
            return (picture(name, 72, 190, 792, 440) + rect(770, 260, 430, 264, INK)
                    + rect(806, 292, 162, 52, JADE) + text(824, 328, badge, 24, PAPER)
                    + text(806, 414, headline, 36, PAPER) + text(806, 474, detail, 24, PAPER))
        self.export_fixture([
            ('湖岸手记', '以山水的层次建立湖岸茶铺的品牌识别。', hero('dawn', '晨间系列', '山影初醒', '青绿来自清晨的第一层山影')),
            ('暮色入盏', '把湖面最后一束暖光留在秋季包装上。', hero('evening', '秋季限定', '落日余温', '朱砂橙与湖绿形成冷暖呼应')),
            ('从茶盏到门店', '秋季上新时同步更新杯套、货架与橱窗。', lines('杯套｜保留连续的山脊线',
                                                   '货架｜以湖绿区分常设茶品', '橱窗｜用暖橙标识季节限定'))],
            pictures=[(0, 'dawn'), (1, 'evening')])
