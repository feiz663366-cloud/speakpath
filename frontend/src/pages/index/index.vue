<script setup lang="ts">
const routes: Record<string, string> = {
  reading: '/pages/practice-read/practice-read',
  free: '/pages/practice-free/practice-free',
  scene: '/pages/practice/practice',
}
const goPractice = (type: string) => uni.navigateTo({ url: routes[type] || routes.scene })
const goEnglish = () => uni.navigateTo({ url: '/pages/english/english' })
const goHistory = () => uni.navigateTo({ url: '/pages/practice-history/practice-history?tab=growth' })
const goProfile = () => uni.navigateTo({ url: '/pages/profile/profile' })
</script>
<template>
  <view class="page">
    <view class="topline"><text class="brand">言练 AI</text><text class="tag">每日练习 · 持续进步</text></view>
    <view class="hero"><text class="eyebrow">YOUR DAILY SPEAKING COACH</text><text class="headline">让每一次开口，\n都比上一次更好。</text><text class="sub">用真实练习，提升表达的逻辑、清晰度与临场反应。</text><button class="primary" @click="goPractice('free')">开始今日训练</button></view>
    <view class="section-head"><text class="section-title">选择训练方式</text><text class="muted">从一次开口开始</text></view>
    <view class="cards">
      <view class="training-card" @click="goPractice('reading')"><view class="symbol blue">读</view><view class="card-title">朗读训练</view><view class="card-desc">练习语感、停顿与表达流畅度</view><text class="arrow">›</text></view>
      <view class="training-card" @click="goPractice('free')"><view class="symbol green">说</view><view class="card-title">自由表达</view><view class="card-desc">围绕话题组织观点，训练逻辑</view><text class="arrow">›</text></view>
      <view class="training-card" @click="goPractice('scene')"><view class="symbol orange">练</view><view class="card-title">情景模拟</view><view class="card-desc">模拟职场沟通与真实对话</view><text class="arrow">›</text></view>
    </view>
    <view class="english-card" @click="goEnglish">
      <view class="english-icon">EN</view>
      <view class="english-copy"><view class="english-title">英语口语训练 <text class="new-tag">新增专区</text></view><view class="english-desc">日常交流 · 旅行英语 · 职场沟通 · AI 情景对话</view></view>
      <text class="english-arrow">›</text>
    </view>
    <view class="growth-link" @click="goHistory">
      <text class="growth-text">查看我的成长记录</text>
      <text class="growth-arrow">›</text>
    </view>
    <view class="growth-link mine-link" @click="goProfile">
      <text class="growth-text">我的 · 会员激活</text>
      <text class="growth-arrow">›</text>
    </view>
    <view class="bottom-note">先练习，再进步。每一次表达都有价值。</view>
  </view>
</template>
<style scoped>
.page{padding:42rpx 34rpx 60rpx}.topline{display:flex;justify-content:space-between;align-items:center;margin-bottom:42rpx}.brand{font-size:36rpx;font-weight:800;letter-spacing:2rpx}.tag,.muted{font-size:22rpx;color:#8b93a3}.hero{background:#172b4d;border-radius:30rpx;padding:42rpx 34rpx;color:#fff;box-shadow:0 18rpx 42rpx rgba(23,43,77,.12)}.eyebrow{font-size:18rpx;letter-spacing:3rpx;color:#a9bddb}.headline{display:block;font-size:48rpx;line-height:1.42;font-weight:800;margin:22rpx 0}.sub{display:block;color:#d4deeb;font-size:24rpx;line-height:1.7}.primary{margin:34rpx 0 0;background:#fff;color:#172b4d;border:0;border-radius:16rpx;font-size:27rpx;font-weight:700}.section-head{display:flex;justify-content:space-between;align-items:center;margin:44rpx 2rpx 22rpx}.section-title{font-size:30rpx;font-weight:750}.cards{display:flex;flex-direction:column;gap:18rpx}.training-card{position:relative;background:#fff;border-radius:22rpx;padding:26rpx;box-shadow:0 8rpx 24rpx rgba(30,45,70,.04)}.symbol{width:66rpx;height:66rpx;border-radius:18rpx;display:flex;align-items:center;justify-content:center;font-size:30rpx;font-weight:800;margin-bottom:16rpx}.blue{background:#eaf1ff;color:#4778cf}.green{background:#e8f6ef;color:#36956b}.orange{background:#fff2e5;color:#d88a3d}.card-title{font-size:29rpx;font-weight:750}.card-desc{font-size:22rpx;color:#8992a2;margin-top:8rpx}.arrow{position:absolute;right:28rpx;top:42rpx;font-size:42rpx;color:#aab2c0}.english-card{display:flex;align-items:center;gap:20rpx;background:#edf3ff;border:1rpx solid #dce7fb;border-radius:22rpx;padding:24rpx;margin-top:20rpx}.english-icon{width:68rpx;height:68rpx;border-radius:18rpx;background:#dce8ff;color:#315da8;display:flex;align-items:center;justify-content:center;font-size:25rpx;font-weight:900}.english-copy{flex:1}.english-title{font-size:29rpx;font-weight:800;color:#1d355b}.new-tag{font-size:18rpx;color:#5278bd;background:#dce8ff;padding:5rpx 10rpx;border-radius:8rpx;margin-left:8rpx}.english-desc{font-size:21rpx;color:#71809a;margin-top:8rpx}.english-arrow{font-size:42rpx;color:#8da2c4}.growth-link{display:flex;align-items:center;justify-content:space-between;background:#fbf4ea;border:1rpx solid #f0e2d2;border-radius:20rpx;padding:24rpx 26rpx;margin-top:20rpx}
.growth-text{font-size:25rpx;font-weight:700;color:#8a5a34}
.mine-link{background:#f4f7fb;border-color:#e2e9f2}
.mine-link .growth-text{color:#4a6382}
.mine-link .growth-arrow{color:#9fb0c7}
.growth-arrow{font-size:34rpx;color:#c9ab8c}
.bottom-note{text-align:center;color:#a0a7b3;font-size:21rpx;margin-top:42rpx}
</style>
