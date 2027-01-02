import { directRecallContexts } from '../next-word.js';
import assert from 'node:assert/strict';

assert.deepEqual(directRecallContexts('还记得我以前说过，学习时“纸鹤”是什么意思吗？','纸鹤',['学习','游戏']),['学习']);
assert.deepEqual(directRecallContexts('你还记得“纸鹤”是什么意思吗？','纸鹤',['学习']),[]);
assert.equal(directRecallContexts('还记得“灯塔”是什么意思吗？','纸鹤',['学习']),null);
assert.equal(directRecallContexts('翻译：“纸鹤”是什么意思','纸鹤',['学习']),null);
assert.equal(directRecallContexts('不要查“纸鹤”的含义','纸鹤',['学习']),null);
assert.equal(directRecallContexts('学习时喜欢“纸鹤”','纸鹤',['学习']),null);
assert.equal(directRecallContexts('学习时'+ 'x'.repeat(2000) +'“纸鹤”是什么意思','纸鹤',['学习']),null);
console.log('PASS exact direct recall cue, explicit context tags, no broader term inference');
assert.equal(directRecallContexts('不是学习，纸鹤在另外场景里，你还记得“纸鹤”吗？','纸鹤',['学习']),null);
assert.equal(directRecallContexts('我不想你查“纸鹤”的含义，你记得吗','纸鹤',['学习']),null);
assert.deepEqual(directRecallContexts('还记得“学习”是什么意思吗？','学习',['学习']),[]);
const {uniqueDirectRecall}=await import('../next-word.js');
const terms=new Map([['纸鹤',['学习']],['灯塔',['写稿']]]);
assert.deepEqual(uniqueDirectRecall('学习时“纸鹤”指什么？',terms),{term:'纸鹤',contexts:['学习']});
assert.equal(uniqueDirectRecall('“纸鹤”和“灯塔”都是什么意思？',terms),null);
assert.equal(uniqueDirectRecall('我说的“别的词”是什么意思？',terms),null);
