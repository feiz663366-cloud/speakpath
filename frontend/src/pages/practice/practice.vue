<script setup lang="ts">
import { ref } from 'vue'
const title = ref('今天你更看重稳定，还是成长？')
const answer = ref('')
const submitted = ref(false)
const submit = () => { if (!answer.value.trim()) { uni.showToast({ title: '先写下你的回答', icon: 'none' }); return } submitted.value = true }
</script>
<template><view class="wrap"><view class="label">今日表达题</view><view class="question">{{ title }}</view><view class="hint">请用 1–2 分钟表达你的观点。可以先给出结论，再解释原因，最后补充例子。</view><textarea v-model="answer" class="answer" placeholder="在这里输入你的练习回答……" maxlength="2000"/><button class="submit" @click="submit">提交练习</button><view v-if="submitted" class="notice">文本练习原型已提交。下一阶段将接入服务端 AI 分析与语音录制。</view></view></template>
<style scoped>.wrap{padding:40rpx 32rpx}.label{font-size:23rpx;color:#5275a9;font-weight:700}.question{font-size:42rpx;line-height:1.45;font-weight:800;margin:24rpx 0}.hint{font-size:25rpx;color:#788395;line-height:1.7;background:#edf2f8;padding:22rpx;border-radius:16rpx}.answer{margin-top:28rpx;background:#fff;border-radius:18rpx;padding:24rpx;width:100%;height:360rpx;font-size:26rpx}.submit{margin-top:26rpx;background:#172b4d;color:#fff;border-radius:16rpx}.notice{margin-top:24rpx;padding:22rpx;background:#eaf5ee;color:#347453;border-radius:14rpx;font-size:23rpx}</style>
