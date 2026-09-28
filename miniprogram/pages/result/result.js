// pages/result/result.js
const app = getApp()

Page({
  data: {
    description: '',
    loading: true,
    recommendations: [],
    disclaimer: '本结果仅供参考，实际归类以海关核定为准',
    mode: 'search', // search / preset
    notFound: false,
    feedbackEmail: ''
  },

  onLoad(options) {
    const description = decodeURIComponent(options.description || '')
    this.setData({ description })
    this.search(description)
    wx.showShareMenu({
      withShareTicket: true,
      menus: ['shareAppMessage', 'shareTimeline']
    })
  },

  // 默认本地搜索（稳定）
  search(description) {
    this.setData({ loading: true, notFound: false })
    app.request({
      path: '/api/classify',
      method: 'POST',
      data: { description },
      success: (res) => {
        if (res.statusCode === 200 && res.data) {
          const recs = res.data.recommendations || []
          this.setData({
            recommendations: recs,
            disclaimer: res.data.disclaimer || this.data.disclaimer,
            mode: res.data.mode || 'search',
            notFound: res.data.status === 'not_found',
            feedbackEmail: (res.data.feedback && res.data.feedback.email) || ''
          })
          if (recs.length > 0) {
            app.addHistory({ description, topResult: recs[0] })
          }
        } else {
          this.setData({ recommendations: [], notFound: true })
        }
      },
      fail: () => {
        this.setData({
          recommendations: [],
          notFound: true,
          disclaimer: '网络连接失败，请检查网络后重试。'
        })
      },
      complete: () => {
        this.setData({ loading: false })
      }
    })
  },

  goBack() {
    wx.navigateBack()
  },

  copyCode(e) {
    const code = e.currentTarget.dataset.code
    wx.setClipboardData({
      data: code,
      success: () => {
        wx.showToast({ title: '已复制编码', icon: 'success' })
      }
    })
  },

  copyFeedbackEmail() {
    if (!this.data.feedbackEmail) return
    wx.setClipboardData({
      data: this.data.feedbackEmail,
      success: () => {
        wx.showToast({ title: '邮箱已复制', icon: 'success' })
      }
    })
  },

  retry() {
    this.setData({ loading: true, recommendations: [], notFound: false })
    this.search(this.data.description)
  },
  onShareAppMessage() {
    return {
      title: `税则通 · ${this.data.description}的归类结果`,
      path: '/pages/index/index'
    }
  },
  onShareTimeline() {
    return {
      title: '税则通 · HS编码智能归类查询'
    }
  }
})
