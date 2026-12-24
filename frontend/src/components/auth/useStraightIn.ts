import { useEffect } from "react";
import { onIphone } from "@/components/mother/iphone";
import { ringingCall, type PhonePortal } from "@/lib/api/actions";
import { openFresh } from "@/lib/openFresh";

/** The icon on an iPhone always opens the page it was made from, also when that was a sign-in page or a link that is used up by now. */
export function useStraightIn(portal: PhonePortal) {
  useEffect(() => {
    if (onIphone() !== "app" || !document.cookie.includes(`careline_${portal}_csrf=`)) return;
    ringingCall(portal).then(
      () => openFresh(`/${portal}`),
      () => {}, // not signed in any more
    );
  }, [portal]);
}
