// pages/result/result.js
const app = getApp()

Page({
  data: {
    description: '',
    loading: true,
    recommendations: [],
    disclaimer: '本结果仅供参考，实际归类以海关核定为准',
    mode: 'search', // search / ai / ai_fallback
    aiLoading: false,
    notFound: false,
    feedbackEmail: ''
  },

  onLoad(options) {
    const description = decodeURIComponent(options.description || '')
    this.setData({ description })
    this.search(description)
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

  // AI智能归类（可选增强）
  aiClassify() {
    this.setData({ aiLoading: true })
    app.request({
      path: '/api/classify/ai',
      method: 'POST',
      data: { description: this.data.description },
      success: (res) => {
        if (res.statusCode === 200 && res.data) {
          const recs = res.data.recommendations || []
          this.setData({
            recommendations: recs,
            disclaimer: res.data.disclaimer || this.data.disclaimer,
            mode: res.data.mode || 'ai',
            notFound: res.data.status === 'not_found' && recs.length === 0,
            feedbackEmail: (res.data.feedback && res.data.feedback.email) || ''
          })
          if (recs.length > 0) {
            wx.showToast({ title: 'AI归类完成', icon: 'success' })
          } else if (res.data.status === 'ai_unavailable') {
            wx.showToast({ title: 'AI暂不可用，已显示数据库结果', icon: 'none' })
          }
        }
      },
      fail: () => {
        wx.showToast({ title: 'AI服务请求失败', icon: 'none' })
      },
      complete: () => {
        this.setData({ aiLoading: false })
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
  }
})
