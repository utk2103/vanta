'use client';

import { forwardRef } from 'react';
import { mediaFileUrl } from '@/lib/api';

type Props = { mediaId: number } & React.VideoHTMLAttributes<HTMLVideoElement>;

// Streams through the proxy, which forwards Range so seeking works.
const VideoPlayer = forwardRef<HTMLVideoElement, Props>(function VideoPlayer({ mediaId, ...rest }, ref) {
  return <video ref={ref} src={mediaFileUrl(mediaId)} controls preload="metadata" className="max-h-[60vh] w-full border border-bd bg-black" {...rest} />;
});

export default VideoPlayer;
