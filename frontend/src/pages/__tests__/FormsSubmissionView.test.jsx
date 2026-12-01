import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

jest.mock('../../lib/api', () => ({
  __esModule: true,
  default: { get: jest.fn() },
  apiError: (error) => String(error && error.message),
}));
jest.mock('../../lib/downloads', () => ({ openAuthedFile: jest.fn() }));
jest.mock('../../lib/downloadUrl', () => ({
  filesUrl: jest.fn((path) => Promise.resolve(`${path}?token=test-token`)),
}));

import api from '../../lib/api';
import { openAuthedFile } from '../../lib/downloads';
import { SubmissionViewModal } from '../Forms';

describe('Forms submission photo view', () => {
  test('renders a new uploaded photo through authenticated image handling', async () => {
    api.get.mockResolvedValueOnce({
      data: {
        template_name_snapshot: 'Pre-start',
        fields: [{
          id: 'evidence',
          label: 'Evidence photos',
          type: 'photo',
          value: [{
            file_url: '/api/files/form_photos/sub-new/photo_0.jpg',
            filename: 'photo_0.jpg',
          }],
        }],
      },
    });

    render(<SubmissionViewModal submissionId="sub-new" onClose={jest.fn()} />);

    const image = await screen.findByAltText('photo_0.jpg');
    await waitFor(() => expect(image).toHaveAttribute(
      'src',
      '/api/files/form_photos/sub-new/photo_0.jpg?token=test-token',
    ));

    fireEvent.click(screen.getByTestId('form-photo-open-0'));
    expect(openAuthedFile).toHaveBeenCalledWith(
      '/api/files/form_photos/sub-new/photo_0.jpg',
      'photo_0.jpg',
    );
  });

  test('renders and opens a new compliance photo through authenticated image handling', async () => {
    api.get.mockResolvedValueOnce({
      data: {
        template_name_snapshot: 'Pre-start',
        fields: [{
          id: 'vehicle-condition',
          label: 'Vehicle condition',
          type: 'compliance',
          value: {
            status: 'at_risk',
            photos: [{
              file_url: '/api/files/form_photos/sub-new/photo_0.jpg',
              filename: 'photo_0.jpg',
            }],
          },
        }],
      },
    });

    render(<SubmissionViewModal submissionId="sub-new" onClose={jest.fn()} />);

    const thumbnail = await screen.findByTestId('compliance-photo-thumb-vehicle-condition-0');
    await waitFor(() => expect(thumbnail.querySelector('img')).toHaveAttribute(
      'src',
      '/api/files/form_photos/sub-new/photo_0.jpg?token=test-token',
    ));

    fireEvent.click(thumbnail);

    const preview = await screen.findByTestId('image-preview-img');
    await waitFor(() => expect(preview).toHaveAttribute(
      'src',
      '/api/files/form_photos/sub-new/photo_0.jpg?token=test-token',
    ));
  });
});