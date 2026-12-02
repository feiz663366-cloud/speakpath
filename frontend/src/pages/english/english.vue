<script setup lang="ts">
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'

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
onLoad(async () => {
  if (!(await guardEntry())) return
})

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

<style lang="scss" scoped>
/* 英语口语 · 入口页
   纸面成绩单：无深色渐变块、无阴影、卡片直角 + 1px 描边。
   选中态一律「边框加重 + 纸白底」，不用蓝/绿色相（语义是「选中」，不是「好/坏」）。 */
.page {
  @include page-shell;
  padding: $sp-6 $page-x 64rpx;
}

/* ---- 抬头：不带底色块，用下部分节线 ---- */
.hero {
  padding-bottom: $sp-6;
  border-bottom: $border-default;
}

.eyebrow {
  display: block;
  @include label;
}

.title {
  display: block;
  margin: $sp-5 0 $sp-4;
  font-family: $font-en;
  font-size: $fs-h1;
  font-weight: $fw-medium;
  line-height: $lh-h1;
  letter-spacing: $ls-tight;
  color: $ink-900;
  white-space: pre-line;
}

.sub {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
  max-width: $prose-max;
}

.hero-tags {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-2;
  margin-top: $sp-5;
}

.hero-tags text {
  padding: 6rpx 14rpx;
  border: 1px solid $border-hairline;
  border-radius: $r-1;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

/* ---- 分节标题 ---- */
.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin: $sp-7 0 $sp-4;
}

.section-title {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.section-note {
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-500;
}

/* ---- 水平选择：两列，用 flex 而不是 grid（小程序 wxss 的 grid 支持不一致） ---- */
.levels {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-3;
}

.level {
  flex: 0 0 calc(50% - #{$sp-3} / 2);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: $sp-2;
  padding: $sp-4 $sp-5;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.level.active {
  background: $paper-050;
  border-color: $ink-900;
}

.level-name {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.level-desc {
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-500;
}

/* ---- 模式 ---- */
.mode-list {
  display: flex;
  flex-direction: column;
  gap: $sp-3;
}

.mode-card {
  display: flex;
  align-items: center;
  gap: $sp-4;
  padding: $sp-4;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.mode-card.selected {
  background: $paper-050;
  border-color: $ink-900;
}

.mode-symbol {
  flex-shrink: 0;
  width: 62rpx;
  height: 62rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  background: $paper-200;
  border-radius: $r-0;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.mode-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: $sp-2;
}

.mode-name {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.mode-desc {
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

/* 单选：空心圈 → 实心点，不靠色相 */
.radio {
  flex-shrink: 0;
  width: 28rpx;
  height: 28rpx;
  border: 1px solid $ink-500;
  border-radius: 50%;
}

.radio.checked {
  border-color: $ink-900;
  background: $ink-900;
}

/* ---- 主题 chips ---- */
.topics {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-3;
}

.topic {
  padding: 12rpx 20rpx;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-1;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
}

.topic.chosen {
  background: $ink-900;
  border-color: $ink-900;
  color: $paper-050;
}

/* ---- 纠错方式 ---- */
.correction-options {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-3;
}

.correction-option {
  flex: 0 0 calc(50% - #{$sp-3} / 2);
  box-sizing: border-box;
  padding: $sp-4;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.correction-option.selected {
  background: $paper-050;
  border-color: $ink-900;
}

.option-title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.option-desc {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-label;
  line-height: 1.5;
  color: $ink-500;
}

/* ---- 实时通话入口：不再是深色渐变卡，改为带描边的可点击整块 ---- */
.call-card {
  display: flex;
  align-items: center;
  gap: $sp-4;
  margin-top: $sp-7;
  padding: $sp-5;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-0;
}

.call-icon {
  flex-shrink: 0;
  width: 66rpx;
  height: 66rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: $paper-200;
  color: $ink-900;
  font-family: Arial, sans-serif;
  font-size: $fs-body-sm;
}

.call-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: $sp-2;
}

.call-title {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.call-badge {
  margin-left: $sp-2;
  padding: 2rpx 10rpx;
  border: 1px solid $border-hairline;
  border-radius: $r-1;
  font-family: $font-cn;
  font-size: $fs-label;
  font-weight: $fw-regular;
  color: $ink-600;
}

.call-desc {
  font-family: $font-cn;
  font-size: $fs-label;
  line-height: $lh-tight;
  color: $ink-600;
}

.call-arrow {
  flex-shrink: 0;
  font-family: $font-en;
  font-size: $fs-h3;
  color: $ink-500;
}

/* ---- 主按钮：墨色实心 / 直角 8rpx / 无阴影 ---- */
.start-button {
  margin-top: $sp-7;
  height: $btn-h;
  line-height: $btn-h;
  padding: 0;
  background: $ink-900;
  color: $paper-050;
  border: none;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  text-align: center;
}

.start-button::after {
  border: none;
}

.start-button text {
  margin-left: $sp-2;
}

.privacy-note {
  display: block;
  margin-top: $sp-5;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-label;
  line-height: $lh-tight;
  color: $ink-500;
}
</style>
