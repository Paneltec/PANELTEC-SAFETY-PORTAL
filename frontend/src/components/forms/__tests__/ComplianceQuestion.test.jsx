import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import ComplianceQuestion from '../ComplianceQuestion';

jest.mock('../../AuthedImage', () => ({ rawSrc, alt, ...props }) => (
  <img src={rawSrc} alt={alt} {...props} />
));

describe('ComplianceQuestion persisted photos', () => {
  test('uses authenticated image rendering for the thumbnail and preview', () => {
    render(
      <ComplianceQuestion
        field={{ id: 'vehicle', label: 'Vehicle condition' }}
        submissionId="sub-1"
        value={{
          status: 'at_risk',
          photos: [{
            stored_name: 'vehicle.jpg',
            filename: 'Vehicle photo',
            file_url: '/api/files/form_photos/sub-1/vehicle.jpg',
          }],
        }}
        readOnly
      />,
    );

    const thumbnail = screen.getByAltText('Vehicle photo');
    expect(thumbnail).toHaveAttribute('src', '/api/files/form_photos/sub-1/vehicle.jpg');

    fireEvent.click(screen.getByTestId('compliance-photo-thumb-vehicle-0'));

    expect(screen.getByTestId('image-preview-img'))
      .toHaveAttribute('src', '/api/files/form_photos/sub-1/vehicle.jpg');
  });

  test('resolves a legacy stored-name photo for the thumbnail and preview', () => {
    render(
      <ComplianceQuestion
        field={{ id: 'vehicle', label: 'Vehicle condition' }}
        submissionId="sub-legacy"
        value={{
          status: 'at_risk',
          photos: [{ stored_name: 'vehicle photo.jpg', filename: 'Vehicle photo' }],
        }}
        readOnly
      />,
    );

    const source = '/api/files/form_photos/sub-legacy/vehicle%20photo.jpg';
    expect(screen.getByAltText('Vehicle photo')).toHaveAttribute('src', source);

    fireEvent.click(screen.getByTestId('compliance-photo-thumb-vehicle-0'));

    expect(screen.getByTestId('image-preview-img')).toHaveAttribute('src', source);
  });

  test('does not render a stored-name-only photo without a submission ID', () => {
    render(
      <ComplianceQuestion
        field={{ id: 'vehicle', label: 'Vehicle condition' }}
        value={{ photos: [{ stored_name: 'vehicle.jpg', filename: 'Vehicle photo' }] }}
        readOnly
      />,
    );

    expect(screen.queryByTestId('compliance-photos-vehicle')).not.toBeInTheDocument();
  });
});