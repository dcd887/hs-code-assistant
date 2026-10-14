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


  // 复制完整归类报告（检索过程+引用清单+免责声明+检索时间+匹配度）
  copyReport() {
    const { description, recommendations, disclaimer, mode } = this.data
    const now = new Date()
    const timeStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
    let lines = []
    lines.push('【商品归类依据检索报告】')
    lines.push(`检索商品：${description}`)
    lines.push(`检索方式：${mode === 'preset' ? '常见商品预置表命中' : '税则数据库关键词匹配'}`)
    lines.push(`检索时间：${timeStr}`)
    lines.push(`税则年度：2026年`)
    lines.push(`数据来源：财政部《中华人民共和国进出口税则（2026）》（本工具非海关官方产品）`)
    lines.push('')
    lines.push('【检索结果与引用清单】')
    if (recommendations.length > 0) {
      recommendations.forEach((r, i) => {
        lines.push(`${i + 1}. ${r.hs_code} ${r.name}`)
        // 匹配度是按命中字段与片段长度算出的检索相关度，不是归类正确率
        lines.push(`   匹配度：${r.confidence_pct}%（检索相关度，非归类正确率）`)
        if (r.basis) lines.push(`   引用依据：${r.basis}`)
        if (r.reason) lines.push(`   检索说明：${r.reason}`)
        if (r.tax) lines.push(`   税率：关税${r.tax.import_tariff} / 增值税${r.tax.vat_rate} / 综合${r.tax.comprehensive_rate}`)
        lines.push('')
      })
    } else {
      lines.push('未检索到匹配结果。')
      lines.push('')
    }
    lines.push('【免责声明】')
    lines.push(disclaimer || '本结果仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。')
    wx.setClipboardData({
      data: lines.join('\n'),
      success: () => wx.showToast({ title: '归类报告已复制', icon: 'success' })
    })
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
