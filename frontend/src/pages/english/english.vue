<script setup lang="ts">
import { ref } from 'vue'

const level = ref('beginner')
const mode = ref('scene')
const topic = ref('daily')
const correctionMode = ref('after')
const levelOptions = [
  { label: '入门', value: 'beginner', desc: '刚开始开口' },
  { label: '初级', value: 'elementary', desc: '简单日常交流' },
  { label: '中级', value: 'intermediate', desc: '能表达观点' },
  { label: '高级', value: 'advanced', desc: '自然深入交流' },
]
const topics = [
  { label: '日常交流', value: 'daily' },
  { label: '旅行出行', value: 'travel' },
  { label: '职场沟通', value: 'work' },
  { label: '求职面试', value: 'interview' },
  { label: '商务交流', value: 'business' },
  { label: '校园学习', value: 'campus' },
]
const start = () => {
  const query = `level=${level.value}&mode=${mode.value}&topic=${topic.value}&correction=${correctionMode.value}`
  uni.navigateTo({ url: `/pages/english-chat/english-chat?${query}` })
}

const startCall = () => {
  const query = `level=${level.value}&mode=${mode.value}&topic=${topic.value}`
  uni.navigateTo({ url: `/pages/english-call/english-call?${query}` })
}
</script>

<template>
  <view class="page">
    <view class="hero">
      <text class="eyebrow">AI ENGLISH SPEAKING COACH</text>
      <text class="title">Practice speaking.
Improve naturally.</text>
      <text class="sub">和 AI 进行真实的多轮英语交流。先开口，再复盘，每次练习都有明确收获。</text>
      <view class="hero-tags"><text>多轮对话</text><text>即时提示</text><text>中文复盘</text></view>
    </view>

    <view class="section-head"><text class="section-title">你的英语水平</text><text class="section-note">AI 会自动调整表达难度</text></view>
    <view class="levels">
      <view v-for="item in levelOptions" :key="item.value" class="level" :class="{ active: level === item.value }" @click="level = item.value">
        <text class="level-name">{{ item.label }}</text><text class="level-desc">{{ item.desc }}</text>
      </view>
    </view>

    <view class="section-head"><text class="section-title">选择练习模式</text></view>
    <view class="mode-list">
      <view class="mode-card" :class="{ selected: mode === 'scene' }" @click="mode = 'scene'">
        <view class="mode-symbol blue">对</view><view class="mode-copy"><text class="mode-name">AI 情景对话</text><text class="mode-desc">像真实交流一样，一轮一轮聊下去</text></view><text class="radio" :class="{ checked: mode === 'scene' }"></text>
      </view>
      <view class="mode-card" :class="{ selected: mode === 'free' }" @click="mode = 'free'">
        <view class="mode-symbol green">说</view><view class="mode-copy"><text class="mode-name">自由口语</text><text class="mode-desc">围绕话题交流，练习观点和细节表达</text></view><text class="radio" :class="{ checked: mode === 'free' }"></text>
      </view>
    </view>

    <view class="section-head"><text class="section-title">练习主题</text></view>
    <view class="topics"><view v-for="item in topics" :key="item.value" class="topic" :class="{ chosen: topic === item.value }" @click="topic = item.value">{{ item.label }}</view></view>

    <view class="section-head"><text class="section-title">纠错方式</text></view>
    <view class="correction-options">
      <view class="correction-option" :class="{ selected: correctionMode === 'after' }" @click="correctionMode = 'after'"><text class="option-title">结束后统一纠错</text><text class="option-desc">保持对话自然，不轻易打断</text></view>
      <view class="correction-option" :class="{ selected: correctionMode === 'instant' }" @click="correctionMode = 'instant'"><text class="option-title">每轮即时提示</text><text class="option-desc">发现明显错误时给出简短建议</text></view>
    </view>

    <view class="call-card" @click="startCall">
      <view class="call-icon">☎</view>
      <view class="call-copy">
        <view class="call-title">实时语音通话 <text class="call-badge">免按键</text></view>
        <view class="call-desc">像打电话一样连续对话，随时可以打断 AI</view>
      </view>
      <text class="call-arrow">›</text>
    </view>

    <button class="start-button" @click="start">开始 AI 口语对话 <text>→</text></button>
    <text class="privacy-note">语音可能经浏览器或第三方服务转写；提交前可检查识别结果。AI 评分仅作学习参考。</text>
  </view>
</template>

<style scoped>
.page{padding:30rpx 30rpx 64rpx;color:#1d293b}.hero{background:linear-gradient(135deg,#172b4d,#254b78);padding:34rpx 30rpx 30rpx;border-radius:28rpx;color:#fff}.eyebrow{display:block;font-size:17rpx;letter-spacing:2.5rpx;color:#b9cce4}.title{display:block;font-size:42rpx;font-weight:850;line-height:1.2;white-space:pre-line;margin:20rpx 0 16rpx}.sub{display:block;font-size:23rpx;line-height:1.65;color:#d7e2f0}.hero-tags{display:flex;gap:10rpx;margin-top:24rpx}.hero-tags text{background:rgba(255,255,255,.13);padding:8rpx 14rpx;border-radius:30rpx;font-size:19rpx;color:#edf4ff}.section-head{display:flex;align-items:baseline;justify-content:space-between;margin:34rpx 2rpx 18rpx}.section-title{font-size:29rpx;font-weight:800}.section-note{font-size:20rpx;color:#929bab}.levels{display:grid;grid-template-columns:repeat(2,1fr);gap:12rpx}.level{background:#fff;border:2rpx solid #e8edf3;border-radius:16rpx;padding:18rpx 20rpx;display:flex;flex-direction:column;gap:7rpx}.level.active{border-color:#7798d0;background:#f5f8ff}.level-name{font-weight:800;font-size:25rpx;color:#283b59}.level-desc{font-size:20rpx;color:#8993a3}.mode-list{display:flex;flex-direction:column;gap:12rpx}.mode-card{display:flex;align-items:center;gap:17rpx;padding:20rpx;background:#fff;border:2rpx solid #edf0f4;border-radius:18rpx}.mode-card.selected{border-color:#8aa4ce;background:#f7f9ff}.mode-symbol{width:62rpx;height:62rpx;border-radius:17rpx;display:flex;align-items:center;justify-content:center;font-size:27rpx;font-weight:800}.mode-symbol.blue{background:#eaf1ff;color:#4778cf}.mode-symbol.green{background:#e8f6ef;color:#36956b}.mode-copy{flex:1;display:flex;flex-direction:column;gap:7rpx}.mode-name{font-size:26rpx;font-weight:750}.mode-desc{font-size:21rpx;color:#8992a2}.radio{width:28rpx;height:28rpx;border:2rpx solid #cbd3df;border-radius:50%}.radio.checked{border:8rpx solid #5279b8}.topics{display:flex;flex-wrap:wrap;gap:12rpx}.topic{padding:14rpx 22rpx;border-radius:30rpx;background:#fff;border:2rpx solid #e9edf3;color:#6d7788;font-size:22rpx}.topic.chosen{background:#edf3ff;color:#315d9e;border-color:#9ab2dc}.correction-options{display:grid;grid-template-columns:1fr 1fr;gap:12rpx}.correction-option{background:#fff;border:2rpx solid #e8edf3;border-radius:16rpx;padding:17rpx}.correction-option.selected{background:#f5f8ff;border-color:#8aa4ce}.option-title{display:block;font-size:22rpx;font-weight:750}.option-desc{display:block;font-size:19rpx;color:#8b95a5;margin-top:8rpx;line-height:1.4}.start-button{margin-top:34rpx;height:92rpx;line-height:92rpx;background:#172b4d;color:#fff;border-radius:17rpx;font-size:28rpx;font-weight:750}.start-button text{margin-left:10rpx}.privacy-note{display:block;text-align:center;color:#9aa3b1;font-size:19rpx;line-height:1.6;margin-top:20rpx}
.call-card{margin-top:26rpx;display:flex;align-items:center;gap:18rpx;padding:24rpx 22rpx;border-radius:20rpx;background:linear-gradient(135deg,#112c46,#1c4568);box-shadow:0 10rpx 26rpx rgba(16,40,64,.22)}
.call-icon{width:66rpx;height:66rpx;border-radius:50%;background:rgba(126,196,255,.18);color:#8fd0ff;display:flex;align-items:center;justify-content:center;font-size:30rpx}
.call-copy{flex:1;display:flex;flex-direction:column;gap:6rpx}
.call-title{font-size:26rpx;font-weight:800;color:#eaf4ff}
.call-badge{font-size:17rpx;font-weight:600;color:#0f2436;background:#7ec4ff;border-radius:20rpx;padding:3rpx 10rpx;margin-left:8rpx}
.call-desc{font-size:20rpx;color:#9fb8d0}
.call-arrow{font-size:32rpx;color:#7ea8cc}
</style>
