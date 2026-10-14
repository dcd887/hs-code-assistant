// pages/about/about.js
Page({
  data: {
    version: '1.0.0',
    privacyUrl: 'https://dcd887.github.io/rewriteany-privacy/hs-code-privacy.html',
    email: 'hq15012670635@163.com',
    dataDate: '2026年税则',
    dataCount: '8972条',
    source: '财政部《进出口税则》',
    icpNumber: '粤ICP备2026137218号'
  },
  onShow() {
    wx.showShareMenu({
      withShareTicket: true,
      menus: ['shareAppMessage', 'shareTimeline']
    })
  },
  openICP() {
    wx.setClipboardData({
      data: 'https://beian.miit.gov.cn/',
      success: () => wx.showToast({ title: '工信部备案查询链接已复制', icon: 'none' })
    })
  },
  copyEmail() {
    wx.setClipboardData({
      data: this.data.email,
      success: () => wx.showToast({ title: '邮箱已复制', icon: 'success' })
    })
  },
  openPrivacy() {
    wx.setClipboardData({
      data: this.data.privacyUrl,
      success: () => wx.showToast({ title: '隐私政策链接已复制', icon: 'success' })
    })
  },
  onShareAppMessage() {
    return {
      title: '税则通 · HS编码智能归类查询',
      path: '/pages/index/index'
    }
  },
  onShareTimeline() {
    return {
      title: '税则通 · HS编码智能归类查询'
    }
  }
})
