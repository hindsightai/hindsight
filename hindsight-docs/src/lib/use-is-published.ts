import {useEffect, useState} from 'react';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';

/**
 * Whether a blog post's date has come, decided in the reader's browser (see scheduled-posts.ts).
 *
 * The server render and the first browser render hide every scheduled post, so they match and
 * hydration stays clean; once mounted, the hook reads the clock and shows the ones now due.
 */
export function useIsPublished(): (permalink: string) => boolean {
  const {siteConfig} = useDocusaurusContext();
  const scheduled = (siteConfig.customFields?.scheduledPosts ?? {}) as Record<string, string>;
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => setNow(Date.now()), []);
  return (permalink) => {
    const route = permalink.slice(siteConfig.baseUrl.length).replace(/^\/|\/$/g, '');
    const date = scheduled[route];
    return !date || (now !== null && Date.parse(date) <= now);
  };
}
