import { configure } from "@testing-library/react";

// `waitFor` and `findBy` for the whole suite: a loaded machine missed Testing Library's 1 s, and
// vitest has no setting for it. A test sets no timeout of its own, and waits with these, not with
// `vi.waitFor`, whose own 1 s no setting changes.
configure({ asyncUtilTimeout: 10_000 });

// What jsdom lacks and the components call: a Range has no box there (the head's team measures
// the title's text by one, Team.tsx).
Range.prototype.getBoundingClientRect = () => new DOMRect();

// Nor object URLs: an attached file's thumbnail is one (attachFiles.tsx). vitest's own stand-in
// reads the Blob's bytes through a jsdom module that jsdom 31.3 renamed, and throws
// (https://github.com/vitest-dev/vitest/issues/12288, fixed by
// https://github.com/vitest-dev/vitest/pull/12353); no test reads a thumbnail's bytes. Remove
// these two once a vitest release has that fix. A test that checks the URLs stubs its own.
let objectUrls = 0;
URL.createObjectURL = () => `blob:test-${++objectUrls}`;
URL.revokeObjectURL = () => {};
