import { describe, expect, it } from 'vitest';
import { drawerSize } from './useTutorDrawer';

describe('Arena tutor drawer', () => {
  it('starts at a third of the window and restores a saved width', () => {
    expect(drawerSize(1440).width).toBe(480);
    expect(drawerSize(1440, 614).width).toBe(614);
    expect(drawerSize(1440, NaN).width).toBe(480);
  });

  it('keeps at least 640 pixels for the editor on small desktops', () => {
    expect(drawerSize(1024, 614).width).toBe(384);
    expect(drawerSize(960)).toEqual({ min: 320, max: 320, width: 320, mobile: false });
    expect(drawerSize(959).mobile).toBe(true);
    expect(drawerSize(390).mobile).toBe(true);
  });

  it('limits extreme preferences on wide screens', () => {
    expect(drawerSize(1920, 10).width).toBe(320);
    expect(drawerSize(1920, 1900).width).toBe(896);
    expect(drawerSize(1440, 1000).width).toBe(748);
  });
});
