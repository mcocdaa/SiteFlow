const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = process.env.SITEFLOW_TEST_URL || 'http://127.0.0.1:8096';
const password = process.env.SITEFLOW_TEST_PASSWORD;
const artifacts = process.env.SITEFLOW_TEST_ARTIFACTS || '/tmp/siteflow-ui-artifacts';
assert(password, '需要 SITEFLOW_TEST_PASSWORD，且测试服务必须使用独立数据目录');

async function main() {
  fs.mkdirSync(artifacts, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROMIUM_PATH || undefined
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('dialog', dialog => dialog.accept());
  try {
    await page.goto(base + '/login');
    await page.locator('input[name="password"]').fill(password);
    await Promise.all([page.waitForURL(base + '/admin'), page.locator('button[type="submit"]').click()]);
    async function checkLocaleButtons() {
      const state = await page.locator('[data-testid="locale-toggle"]').evaluateAll(buttons => buttons.map(button => ({
        svg: button.querySelectorAll('svg.icon').length,
        text: button.textContent.trim(),
        tip: button.getAttribute('data-hover-tip') || button.getAttribute('data-tip') || '',
        ariaLabel: button.getAttribute('aria-label') || '',
        hasTitle: button.hasAttribute('title'),
        emoji: button.textContent.includes('🌐')
      })));
      assert(state.length > 0, '页面必须有语言切换按钮');
      state.forEach(button => {
        assert.equal(button.svg, 1, '语言切换使用一个 SVG 图标');
        assert.equal(button.text, '', '语言按钮为纯图标按钮，无内嵌文字');
        assert(['切换为英文', 'Switch to Chinese'].includes(button.tip), '语言按钮悬浮提示必须正确');
        assert.equal(button.ariaLabel, button.tip, '语言按钮无障碍标签需与悬浮提示一致');
        assert.equal(button.hasTitle, false, '语言按钮不应保留原生 title');
        assert.equal(button.emoji, false, '语言按钮不能使用表情图标');
      });
    }
    await checkLocaleButtons();
    await page.locator('#lang-toggle-btn svg').click();
    await checkLocaleButtons();
    await page.locator('#lang-toggle-btn').click();
    await checkLocaleButtons();
    assert.equal(await page.locator('.content-choices .btn').count(), 6, '所有添加方式使用统一入口');
    await page.locator('[data-panel="upload-panel"]').click();
    assert.equal(await page.locator('#file-input').getAttribute('multiple'), '', '支持多选');
    let failOnce = true;
    await page.route('**/api/admin/projects/upload', async route => {
      if (failOnce) {
        failOnce = false;
        await route.fulfill({ status: 503, contentType: 'application/json', body: '{"ok":false,"error":"测试上传失败"}' });
      } else await route.continue();
    });
    const stamp = Date.now();
    await page.locator('#file-input').setInputFiles([
      { name: '批量一-' + stamp + '.html', mimeType: 'text/html', buffer: Buffer.from('<h1>批量一</h1>') },
      { name: '批量二-' + stamp + '.zip', mimeType: 'application/zip', buffer: Buffer.from('UEsDBBQAAAAIADIcXl3shaAlDAAAAAwAAAAKAAAAaW5kZXguaHRtbLPJMLSL8gyw0QfSAFBLAQIUAxQAAAAIADIcXl3shaAlDAAAAAwAAAAKAAAAAAAAAAAAAACAAQAAAABpbmRleC5odG1sUEsFBgAAAAABAAEAOAAAADQAAAAAAA==', 'base64') }
    ]);
    const success = page.locator('#upload-results .is-success');
    const failure = page.locator('#upload-results .is-error');
    await failure.locator('.upload-retry').waitFor({ state: 'visible' });
    assert.equal(await page.locator('#upload-results .upload-result').count(), 2);
    assert.equal(await failure.locator('.upload-message').textContent(), '测试上传失败');
    assert(await page.locator('#retry-uploads').isHidden(), '单个失败项只显示行内重试');
    const copy = success.getByRole('button', { name: /复制链接/ });
    const open = success.getByRole('link', { name: /查看/ });
    await copy.focus();
    assert.equal(await page.locator('#sf-hover-tooltip').innerText(), '复制链接');
    const url = await open.evaluate(a => a.href);
    assert.equal(url, await page.locator('#project-list .row a[target="_blank"]').evaluate(a => a.href));
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin: base });
    await copy.press('Enter');
    await success.locator('.upload-copy[data-hover-tip="链接已复制"]').waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), url, '复制完整的作品地址');
    await page.locator('#lang-toggle-btn').click();
    assert.equal(await success.locator('a').getAttribute('data-hover-tip'), 'Open');
    assert.equal(await failure.locator('.upload-retry').textContent(), 'Retry');
    await page.locator('#lang-toggle-btn').click();
    await page.context().clearPermissions();
    await page.context().grantPermissions([], { origin: base });
    await success.locator('.upload-copy').click();
    const manualLink = success.getByRole('textbox', { name: '请手动复制链接' });
    assert.equal(await manualLink.inputValue(), url, '剪贴板不可用时显示同一个地址');
    assert(await manualLink.evaluate(el => document.activeElement === el && el.selectionStart === 0
      && el.selectionEnd === el.value.length), '手动复制时链接已全部选中');
    await page.context().clearPermissions();
    const [work] = await Promise.all([page.waitForEvent('popup'), open.click()]);
    assert.equal(await work.locator('h1').innerText(), 'ZIP', '新标签打开上传的作品');
    await work.close();
    await page.bringToFront();
    await page.mouse.move(0, 0);
    await page.locator('#dropzone').focus();
    await success.waitFor({ state: 'detached', timeout: 8000 });
    assert(await failure.isVisible(), '成功项收起时保留失败项');
    await failure.locator('.upload-retry').click();
    await page.waitForFunction(() => !document.querySelector('#dropzone').disabled && document.querySelector('#retry-uploads').hidden);
    assert.equal(await page.locator('#project-list .row').count(), 2, '重试只处理失败文件');
    await page.unroute('**/api/admin/projects/upload');
    await page.setViewportSize({ width: 390, height: 844 });
    const names = ['甲.zip', '乙.zip'].map(suffix => '设计讨论会-完整演示文稿-现场放映版-' + suffix);
    await page.locator('#file-input').setInputFiles(names.map(name => ({
      name, mimeType: 'application/zip', buffer: Buffer.from('无效压缩包')
    })));
    await page.locator('#retry-uploads').waitFor({ state: 'visible' });
    const filenames = failure.locator('.upload-name');
    assert.deepEqual(await filenames.allTextContents(), names);
    assert(await filenames.evaluateAll(items => items.every(el =>
      el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight
      && el.getBoundingClientRect().right <= el.closest('li').querySelector('.upload-retry').getBoundingClientRect().left
    )), '窄屏上名称末尾可区分，重试按钮不遮住文件名');
    await page.locator('#upload-panel').screenshot({ path: path.join(artifacts, 'upload-mobile.png') });
    await page.locator('#retry-uploads').click();
    await page.locator('#retry-uploads').waitFor({ state: 'visible' });
    assert.equal(await failure.count(), 2, '批量重试失败后每个文件只保留一行');
    assert.equal(await page.locator('#project-list .row').count(), 2, '批量重试不重复上传成功项');
    await failure.first().locator('.upload-dismiss').click();
    assert(await page.locator('#retry-uploads').isHidden());
    await failure.locator('.upload-dismiss').click();
    await page.setViewportSize({ width: 1440, height: 1000 });
    const transfer = await page.evaluateHandle(stamp => {
      const transfer = new DataTransfer();
      transfer.items.add(new File(['<h1>拖拽一</h1>'], '拖拽一-' + stamp + '.html', { type: 'text/html' }));
      transfer.items.add(new File(['<h1>拖拽二</h1>'], '拖拽二-' + stamp + '.html', { type: 'text/html' }));
      return transfer;
    }, stamp);
    await page.locator('#dropzone').dispatchEvent('drop', { dataTransfer: transfer });
    await page.waitForFunction(() => document.querySelectorAll('#project-list .row').length === 4);
    await page.screenshot({ path: path.join(artifacts, 'admin-desktop.png'), fullPage: true });
    console.log('通过：统一入口、多选、批量拖拽、失败重试不重复创建');

    const rowId = await page.locator('#project-list .row').first().getAttribute('data-id');
    const row = () => page.locator('.row[data-id="' + rowId + '"]');
    const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64');
    async function setCover() {
      await row().locator('[data-action="edit"]').last().click();
      await row().locator('input[name="cover"]').setInputFiles({ name: 'cover.png', mimeType: 'image/png', buffer: image });
      await Promise.all([page.waitForEvent('load'), row().locator('[data-action="save"]').click()]);
      return row().locator('img.thumb').getAttribute('src');
    }
    const firstCover = await setCover();
    const secondCover = await setCover();
    assert.notEqual(firstCover, secondCover, '封面地址变化以避开旧缓存');
    await row().locator('img.thumb').click();
    await Promise.all([page.waitForEvent('load'), row().locator('[data-action="remove-cover"]').click()]);
    assert.equal(await row().locator('img.thumb').count(), 0, '恢复默认封面');
    console.log('通过：封面连续替换、点击封面编辑、恢复默认封面');

    await page.locator('[data-panel="link-panel"]').click();
    await page.locator('#link-url').fill(base + '/healthz');
    await Promise.all([page.waitForEvent('load'), page.locator('#link-url').press('Enter')]);
    assert.equal(await page.locator('#project-list .row[data-type="link"]').count(), 1, '链接入口支持回车添加');
    await Promise.all([page.waitForURL(/\/admin\/projects\/\d+$/), page.locator('[data-action="create-app"][data-type="space"]').click()]);
    assert.equal(await page.locator('#space-theme-section').count(), 0, '空间外观设置已移除');
    assert.equal(await page.locator('.content-choices .btn').count(), 6, '空间与根管理台使用相同添加入口');
    await page.locator('[data-panel="upload-panel"]').click();
    await page.locator('#file-input').setInputFiles([
      { name: '空间内一.html', mimeType: 'text/html', buffer: Buffer.from('<h1>空间内一</h1>') },
      { name: '空间内二.html', mimeType: 'text/html', buffer: Buffer.from('<h1>空间内二</h1>') }
    ]);
    await page.waitForFunction(() => document.querySelectorAll('#project-list .row').length === 2);
    const childIds = await page.locator('#project-list .row').evaluateAll(rows => rows.map(row => Number(row.dataset.id)));
    await page.goto(base + '/admin');
    for (const id of childIds) assert.equal(await page.locator('.row[data-id="' + id + '"]').count(), 0, '空间子项不能出现在根列表');
    console.log('通过：链接添加、空间内统一入口及批量上传的归属');

    await Promise.all([page.waitForURL(/\/admin\/projects\/\d+$/), page.locator('[data-action="create-app"][data-type="blog"]').click()]);
    const blogUrl = page.url();
    await page.locator('#f-title').fill('博客信息测试');
    await page.locator('#f-description').fill('更新博客描述');
    await Promise.all([page.waitForEvent('load'), page.locator('#blog-settings button').click()]);
    assert.equal(await page.locator('#f-title').inputValue(), '博客信息测试', '博客信息能正常保存');
    await page.locator('a[href$="/posts/new"]').click();
    const postTitle = '浏览器测试文章-' + stamp;
    await page.locator('[name="title"]').fill(postTitle);
    await page.locator('[name="body"]').fill('# 正文\n\n保存失败时这段内容仍应保留。');
    await page.route('**/api/admin/projects/*/posts', route => route.fulfill({ status: 500, contentType: 'text/html', body: 'server failure' }));
    await page.locator('#save-post').click();
    await page.waitForFunction(() => document.querySelector('#save-state').classList.contains('is-error'));
    assert((await page.locator('#save-state').textContent()).includes('保存失败'));
    assert((await page.locator('[name="body"]').inputValue()).includes('这段内容仍应保留'));
    await page.screenshot({ path: path.join(artifacts, 'blog-save-error.png'), fullPage: true });
    await page.unroute('**/api/admin/projects/*/posts');
    await page.route('**/api/admin/projects/*/posts', route => route.abort());
    await page.locator('#save-post').click();
    await page.waitForFunction(() => document.querySelector('#save-state').textContent.includes('网络连接失败'));
    await page.unroute('**/api/admin/projects/*/posts');
    await page.locator('#save-post').click();
    await page.locator('#post-saved').waitFor({ state: 'visible' });
    assert((await page.locator('#saved-post-title').textContent()).includes(postTitle));
    await page.locator('#view-post').click();
    assert((await page.locator('body').textContent()).includes('保存失败时这段内容仍应保留'));
    await page.goto(blogUrl);
    await page.locator('.post-edit-link').click();
    await page.locator('[name="body"]').fill('修改后的正文');
    await page.screenshot({ path: path.join(artifacts, 'blog-editor-desktop.png'), fullPage: true });
    await page.locator('#save-post').click();
    await page.locator('#post-saved').waitFor({ state: 'visible' });
    await page.locator('#continue-post').click();
    assert.equal(await page.locator('[name="body"]').inputValue(), '修改后的正文');
    const editUrl = page.url();
    await page.getByTestId('locale-toggle').click();
    await checkLocaleButtons();
    assert.equal(await page.locator('#save-post').textContent(), 'Save post');
    assert.equal(await page.locator('[name="title"]').inputValue(), postTitle, '切换语言不能改写文章内容');
    await page.getByTestId('locale-toggle').click();
    await page.goto(blogUrl + '/posts/new');
    await page.locator('[name="title"]').fill(postTitle);
    await page.locator('[name="body"]').fill('重复网址标识测试');
    const [duplicate] = await Promise.all([
      page.waitForResponse('**/api/admin/projects/*/posts'),
      page.locator('#save-post').click()
    ]);
    assert.equal(duplicate.status(), 422, '管理端拒绝重复文章网址');
    await page.locator('#save-state.is-error').waitFor();
    assert((await page.locator('#save-state').innerText()).includes('文章网址标识已存在'));
    assert.equal(await page.locator('[name="body"]').inputValue(), '重复网址标识测试');
    await page.goto(editUrl);
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '手机编辑器不能横向溢出');
    await page.screenshot({ path: path.join(artifacts, 'blog-editor-mobile.png'), fullPage: true });
    await page.goto(base + '/admin');
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '手机管理台不能横向溢出');
    await page.screenshot({ path: path.join(artifacts, 'admin-mobile.png'), fullPage: true });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(artifacts, 'admin-dark.png'), fullPage: true });
    console.log('通过：独立文章编辑、HTTP/网络错误提示与输入保留、保存与继续编辑、中英切换、手机布局');
    assert.deepEqual(errors, [], '浏览器控制台不能有脚本异常');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
